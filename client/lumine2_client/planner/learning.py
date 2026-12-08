"""Actor role and diagnostic input receipts; no game-outcome attribution."""

GOAL_MARKER = "{{LUMINE_CURRENT_SUBGOAL}}"
FOLLOW_INSTRUCTIONS = "根据实时画面和已有上下文持续自主操作，优先遵守用户总目标和约束。外部注入的指导用于理解阶段目标、前置条件或澄清文字与情境；具体路线、避障、攀爬、战斗、按键及操作时机由我依据当前画面自行决定，不机械照搬过时的局部建议。若确实看不懂文字、条件或情况，或多次尝试后发现无法解释的矛盾，可在自主思考中简短说清困惑及看到的依据；正常推进不必额外报告，不必每帧思考，也不等待答复才继续操作。"


def applied_slice(receipt, mouse, keys):
    """Called only after the input backend acknowledged this slice's commands."""
    receipt['applied_slices'] += 1
    receipt['nonzero_slices'] += int(bool(keys) or any(mouse))
    for key in keys:
        receipt['key_slices'][key] = receipt['key_slices'].get(key, 0)+1
    receipt['mouse_dx'] += mouse[0]
    receipt['mouse_dy'] += mouse[1]
    receipt['mouse_distance'] += abs(mouse[0])+abs(mouse[1])
    receipt['wheel'] += mouse[2]


def new_receipt():
    return dict(applied_slices=0, nonzero_slices=0, key_slices={}, mouse_dx=0,
                mouse_dy=0, mouse_distance=0, wheel=0, input_error=False)


def merge_receipt(target, receipt):
    for key in ('applied_slices', 'nonzero_slices', 'mouse_dx', 'mouse_dy', 'mouse_distance', 'wheel'):
        target[key] = target.get(key, 0)+receipt.get(key, 0)
    keys = target.setdefault('key_slices', {})
    for key, n in receipt.get('key_slices', {}).items(): keys[key] = keys.get(key, 0)+n
    target['input_errors'] = target.get('input_errors', 0)+int(bool(receipt.get('input_error')))
    target['empty_batches'] = target.get('empty_batches', 0)+int(
        receipt.get('applied_slices', 0)>0 and receipt.get('nonzero_slices', 0)==0)


def normalized(text):
    return ''.join(text.split()).strip('。.!！')

