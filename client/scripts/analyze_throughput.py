#!/usr/bin/env python3
"""Summarize recorded throughput without replaying input or contacting a model."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import statistics


def read_jsonl(path):
    with Path(path).open(encoding='utf-8') as source:
        return [json.loads(line) for line in source if line.strip()]


def describe(values):
    values = sorted(v for v in values if isinstance(v, (int, float)))
    if not values:
        return {'count': 0}
    def quantile(p):
        return values[int((len(values) - 1) * p)]
    return dict(count=len(values), mean=statistics.mean(values),
                median=statistics.median(values), p05=quantile(.05),
                p95=quantile(.95), p99=quantile(.99), minimum=values[0], maximum=values[-1])


def write_csv(path, rows, fields=None):
    if fields is None:
        fields = list(dict.fromkeys(key for row in rows for key in row))
    with Path(path).open('w', encoding='utf-8-sig', newline='') as target:
        writer = csv.DictWriter(target, fields)
        writer.writeheader()
        writer.writerows(rows)


def analyze(prefix, client_log, out_dir):
    prefix, out_dir = Path(prefix), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    origin = json.loads(Path(str(prefix) + '.origin.json').read_text())
    seconds = read_jsonl(str(prefix) + '.seconds.jsonl')
    raw_events = read_jsonl(str(prefix) + '.events.jsonl')
    logs = read_jsonl(client_log)
    duration = origin['duration_seconds']
    if [row['second'] for row in seconds] != list(range(len(seconds))):
        raise ValueError('Per-second windows are duplicated, missing or unordered')
    # Only complete one-second buckets enter the rates. Preserve a final partial
    # bucket in the raw log, but never mix its events into full-second averages.
    events = [event for event in raw_events if event['second'] < len(seconds)]
    totals = Counter(event['event'] for event in events)
    for key in seconds[0] if seconds else []:
        if key in ('second', 'start_unix'):
            continue
        if sum(row[key] for row in seconds) != totals[key]:
            raise ValueError('Event totals do not match per-second counts: ' + key)
    responses = [event for event in events if event['event'] == 'response']
    good = [event for event in responses if 200 <= event.get('http_status', 0) < 300]
    requests = [{k: row.get(k) for k in (
        'elapsed_seconds', 'request_id', 'http_status', 'thinking', 'request_ms',
        'prompt_tokens', 'completion_tokens', 'reply_chars', 'thought_chars',
        'server_latency_ms', 'server_gpu_wall_ms')} for row in responses]
    groups = {}
    for label, thinking in (('action_only', False), ('thinking', True)):
        group = [row for row in good if row.get('thinking') is thinking]
        groups[label] = {key: describe([row.get(key) for row in group]) for key in (
            'request_ms', 'completion_tokens', 'prompt_tokens', 'reply_chars',
            'thought_chars', 'server_latency_ms', 'server_gpu_wall_ms')}
    executed = [row for row in logs if row.get('action_status') == 'executed']
    gaps = [(b['action_started_at_unix'] - a['action_finished_at_unix']) * 1000
            for a, b in zip(executed, executed[1:])]
    long_gaps = [{'from_observation': a['observation_index'],
                  'to_observation': b['observation_index'],
                  'gap_ms': (b['action_started_at_unix'] - a['action_finished_at_unix']) * 1000,
                  'next_request_ms': b.get('inference_latency_ms'),
                  'thinking': b.get('reasoning_emitted')}
                 for a, b in zip(executed, executed[1:])
                 if (b['action_started_at_unix'] - a['action_finished_at_unix']) * 1000 > 30]
    tracked = ('capture', 'sample', 'sample_unique', 'request_started', 'response_ok',
               'batch_completed', 'slice_completed', 'slice_nonzero', 'qmp_event_items')
    timing_breakdown = {}
    for label, thinking in (('action_only', False), ('thinking', True)):
        group = [row for row in logs if row.get('reasoning_emitted') is thinking
                 and row.get('inference_status') == 'completed']
        timing = {}
        for key in ('request_json_encode_ms', 'response_json_decode_ms'):
            timing[key] = describe([row.get('transport_timing', {}).get(key) for row in group])
        for key in ('body_receive_ms', 'json_decode_ms', 'server_total_ms',
                    'handler_before_response_ms', 'response_json_encode_ms'):
            timing[key] = describe([row.get('transport_timing', {}).get('server_timing', {}).get(key) for row in group])
        timing['native_client_http_ms'] = describe([row.get('inference_latency_ms') for row in group])
        timing['preprocess_until_http_ms'] = describe([
            (row['request_started_at_unix'] - row['inference_started_at_unix']) * 1000
            for row in group if row.get('request_started_at_unix') is not None])
        timing['client_minus_server_handler_ms'] = describe([
            row['inference_latency_ms'] - row['transport_timing']['server_timing']['handler_before_response_ms']
            for row in group if row.get('transport_timing', {}).get('server_timing', {}).get('handler_before_response_ms') is not None])
        timing_breakdown[label] = timing
    summary = {
        'window': origin,
        'complete_window': len(seconds) == duration,
        'seconds_recorded': len(seconds),
        'partial_bucket_events_excluded': len(raw_events) - len(events),
        'last_event_seconds': max((event['elapsed_seconds'] for event in raw_events), default=0),
        'counts': dict(totals),
        'per_second': {key: describe([row[key] for row in seconds]) for key in tracked},
        'response_groups': groups,
        'timing_breakdown': timing_breakdown,
        'all_request_ms': describe([row['request_ms'] for row in good]),
        'client_statuses': dict(Counter(row.get('action_status') for row in logs)),
        'completed_inference_errors': [{k: row.get(k) for k in (
            'observation_index', 'error_phase', 'error_type', 'http_status', 'error')}
            for row in logs if 'error' in row and row.get('inference_status') != 'cancelled'],
        'observation_age_ms': describe([row.get('observation_age_ms') for row in logs]),
        'batch_duration_ms': describe([(row['action_finished_at_unix'] - row['action_started_at_unix']) * 1000 for row in executed]),
        'handoff_gap_ms': describe(gaps),
        'handoffs_over_30ms': len(long_gaps),
        'handoffs_over_200ms': sum(gap > 200 for gap in gaps),
        'seconds_below_4_samples': sum(row['sample'] < 4 for row in seconds),
        'seconds_below_24_slices': sum(row['slice_completed'] < 24 for row in seconds),
    }
    write_csv(out_dir / 'per-second.csv', seconds)
    write_csv(out_dir / 'per-request.csv', requests)
    write_csv(out_dir / 'long-handoffs.csv', long_gaps, (
        'from_observation', 'to_observation', 'gap_ms', 'next_request_ms', 'thinking'))
    (out_dir / 'summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    return summary, seconds, good


def plot(seconds, responses, path):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, 1, figsize=(12, 9), sharex=True,
                             gridspec_kw={'height_ratios': [1, 1, 1.2]})
    x = [row['second'] for row in seconds]
    for key, label, color in [('capture', 'Captured frames', '#3a9d5d'),
                              ('sample', 'Model samples', '#2364aa'),
                              ('response_ok', 'Successful replies', '#d77a15')]:
        axes[0].plot(x, [row[key] for row in seconds], label=label, color=color, linewidth=.8, alpha=.85)
    axes[0].axhline(5, color='#555', linestyle='--', linewidth=.8, label='5 FPS target')
    axes[0].set_ylabel('Frames / requests per second')
    axes[0].set_ylim(bottom=0)
    axes[0].legend(loc='lower right', ncol=2, fontsize=8)
    for key, label, color in [('slice_completed', 'Executed action slices', '#2364aa'),
                              ('slice_nonzero', 'Nonzero action slices', '#d77a15')]:
        axes[1].plot(x, [row[key] for row in seconds], label=label, color=color, linewidth=.8)
    axes[1].axhline(30, color='#555', linestyle='--', linewidth=.8, label='30 Hz target')
    axes[1].set_ylabel('Action slices per second')
    axes[1].set_ylim(bottom=0)
    axes[1].legend(loc='lower right', ncol=3, fontsize=8)
    for thinking, label, color in [(False, 'Action-only reply', '#2364aa'), (True, 'Reply with thought', '#c43c39')]:
        group = [row for row in responses if row.get('thinking') is thinking]
        axes[2].scatter([row['elapsed_seconds'] for row in group], [row['request_ms'] for row in group], s=7, alpha=.65, label=label, color=color, rasterized=True)
    axes[2].axhline(200, color='#555', linestyle='--', linewidth=.8, label='200 ms action window')
    axes[2].set_ylabel('HTTP response latency (ms)')
    axes[2].set_ylim(bottom=0)
    axes[2].set_xlabel('Seconds since first model sample')
    axes[2].legend(loc='upper right', fontsize=8)
    for axis in axes:
        axis.grid(alpha=.2)
        axis.spines[['top', 'right']].set_visible(False)
    fig.suptitle('Lumine2: exact one-second throughput and response latency')
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--metrics-prefix', required=True, type=Path)
    parser.add_argument('--client-log', required=True, type=Path)
    parser.add_argument('--out-dir', required=True, type=Path)
    parser.add_argument('--plot', action='store_true', help='Requires matplotlib; never needed by the client runtime')
    args = parser.parse_args()
    summary, seconds, responses = analyze(args.metrics_prefix, args.client_log, args.out_dir)
    if args.plot:
        plot(seconds, responses, args.out_dir / 'throughput.png')
    print(json.dumps({'complete_window': summary['complete_window'],
                      'seconds_recorded': summary['seconds_recorded'],
                      'rates': {key: value.get('mean') for key, value in summary['per_second'].items()},
                      'output': str(args.out_dir)}))


if __name__ == '__main__':
    main()
