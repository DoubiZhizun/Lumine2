"""Continuous model-authored visual history, pinned intent and retrieved notes."""
from collections import deque
import json
from .protocol import SYSTEM_PROMPT, DECISION_SCHEMA


def visual_note(item):
    """Whitelist model text from both new rounds and legacy saved episodes."""
    return {"round_id":item.get("round_id"), "time":item.get("time"),
            "state_delta":[{k:v[k] for k in ('kind','text') if k in v} for v in item.get('state_delta',[])],
            "instruction":item.get('instruction',item.get('plan')), "say":item.get('say'),
            "evidence_frame":item.get('evidence_frame')}


def visible_instruction(guidance):
    if not guidance:return None
    return {k:guidance[k] for k in ('text','issued_at','source_round') if k in guidance}


class GameContext:
    def __init__(self,config,episodes=()):
        self.config=config
        self.recent=deque(maxlen=config.recent_rounds)
        self.episodes=deque((visual_note(v) for v in episodes),maxlen=config.episode_limit)

    def accept(self,round_id,timestamp,decision,frame):
        item=visual_note({"round_id":round_id,"time":timestamp,**decision,"evidence_frame":frame})
        if decision['state_delta'] or decision['instruction'] is not None or decision['say']:
            self.recent.append(item)
            self.episodes.append(item)

    def build(self,*,scope,goal,constraints,guidance,frames,messages,memories,now,last_output_error=None,
              cognition=None,actor_thoughts=(),workpad=None,ocr_observations=(),ocr_status=None):
        cfg=self.config
        if cfg.decision_mode in {'stateful','workspace'}:
            from .stateful import build_context
            return build_context(self,scope=scope,goal=goal,constraints=constraints,
                                 guidance=visible_instruction(guidance),frames=frames,messages=messages,
                                 memories=memories,now=now,last_output_error=last_output_error,
                                 cognition=cognition,actor_thoughts=actor_thoughts,workpad=workpad,
                                 ocr_observations=ocr_observations,ocr_status=ocr_status)
        notes=[{k:m[k] for k in ('id','kind','text','confidence','source_round','created') if k in m} for m in memories]
        checkpoint={"game_scope":scope,"user_goal_verbatim":goal,"user_constraints_verbatim":constraints,
                    "visual_history":[visual_note(v) for v in self.episodes],"relevant_memories":notes,
                    "memory_source":"model_authored_notes; observations and inferences retain their stated provenance"}
        current={"now":now,"last_instruction":visible_instruction(guidance),
                 "recent_observations":[visual_note(v) for v in self.recent if now-v['time']<=cfg.recent_seconds],
                 "last_output_error":last_output_error,
                 "new_user_messages":[{k:m[k] for k in ('seq','kind','text')} for m in messages],
                 "image_manifest":[{**{k:f[k] for k in ('frame_id','captured_at','observation_index','actor_session_id')},
                                    "source":f.get('source','recent_actor_capture')} for f in frames]}
        def text_bytes():return len(json.dumps([checkpoint,current],ensure_ascii=False).encode('utf-8'))
        for collection in (current['recent_observations'],checkpoint['visual_history'],checkpoint['relevant_memories']):
            while text_bytes()>cfg.context_text_bytes and collection:collection.pop(0)
        if text_bytes()>cfg.context_text_bytes:raise ValueError('Pinned intent/messages exceed context UTF-8 byte budget')
        content=[{"type":"input_text","text":json.dumps(current,ensure_ascii=False,separators=(',',':'))}]
        for frame in frames:
            content.extend([{"type":"input_text","text":f"截图 {frame['frame_id']}，采集时间 {frame['captured_at']}"},
                            {"type":"input_image","image_url":frame['data_url'],"detail":"original"}])
        return {"model":cfg.model,"instructions":SYSTEM_PROMPT,"reasoning":{"effort":cfg.reasoning_effort},
                "max_output_tokens":cfg.max_output_tokens,"stream":True,"store":False,"tool_choice":"none",
                "text":{"format":{"type":"json_schema","name":"game_decision_v4","schema":DECISION_SCHEMA}},
                "input":[{"role":"user","content":[{"type":"input_text","text":json.dumps(checkpoint,ensure_ascii=False,separators=(',',':'))}]},
                         {"role":"user","content":content}]}, {
                    "context_utf8_bytes":text_bytes(),"image_count":len(frames),"episode_count":len(checkpoint['visual_history']),
                    "memory_count":len(checkpoint['relevant_memories']),"recent_event_count":len(current['recent_observations'])}
