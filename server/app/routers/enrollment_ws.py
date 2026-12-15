"""
Enrollment WebSocket Endpoints
================================
Server-driven enrollment flow. FE chỉ cần stream landmarks + hiển thị hướng dẫn.

Flow Calibrate:
  Server → ready
  FE     → {type:"start"} khi user sẵn sàng
  FE     ← stream {p} liên tục (chỉ cần pose)
  Server   thu đủ frames → lưu shoulder_width
  Server → "done" + close(1000)

Flow Fine-tune:
  Server → instruction (word + attempt + video_url)
  FE     → hiển thị video mẫu, user xem xong ấn "bắt đầu"
  FE     → {type:"start"}
  FE     ← stream {p,l,r,t} liên tục
  Server   thu đủ COLLECT_TARGET_FRAMES → validate quality
  Server → "next"   (nếu OK) hoặc "retry" (nếu kém)
  ...
  Server → "finetuning" → "done" + close(1000)

Keepalive: Mọi message FE gửi (kể cả landmark khi chưa "start") đều reset timeout.
"""

import json
import time
import asyncio
import logging
import numpy as np
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query

from app.utils.auth_helpers import resolve_ws_token

from app.pipelines.user_enrollment import (
    UserEnrollmentManager, EnrollmentConfig, UserProfile,
)
from app.routers.vsl_ws import verify_clerk_token, extract_user_id, get_enrollment_manager

logger = logging.getLogger(__name__)
router = APIRouter()

# ── Constants ─────────────────────────────────────────────────────────────────
CALIBRATE_TARGET_FRAMES = 60   # frames để đo shoulder width

COLLECT_TARGET_FRAMES   = 60   # frames thu mỗi lần ký
ATTEMPTS_PER_WORD       = 3    # số lần ký mỗi từ
MIN_VALID_HAND_FRAMES   = 10   # tối thiểu frames phải thấy tay để accept
MAX_RETRIES_PER_ATTEMPT = 3    # retry quá số này → tự skip
MIN_WORDS_REQUIRED      = 3    # cần ít nhất 3 từ có sample hợp lệ
MAX_WORDS               = 5    # giới hạn tối đa (fallback khi từ fail)

MSG_TIMEOUT             = 30.0 # timeout per-message (giây). Bất kỳ message nào cũng reset.

# HuggingFace video URL base
HF_VIDEO_BASE = 'https://huggingface.co/datasets/Lakeserl/SignConnect/resolve/main/Videos'

# Mapping: word (key trong label_map, không dấu cách) → video filename trên HF
WORD_VIDEO_MAP = {
    'chào'      : 'W00489.mp4',
    'chàomừng'  : 'W00492.mp4',
    'xinlỗi'    : 'W03990.mp4',
    'bạn'       : 'W00110B.mp4',
    'giúpđỡ'    : 'W01497B.mp4',
    'cha'       : 'W00481.mp4',
    'ănuống'    : 'W00042.mp4',
    'bạntrai'   : 'W00112B.mp4',
    'bạngái'    : 'W00111B.mp4',
    'chamẹ'     : 'W00482.mp4',
}
# ──────────────────────────────────────────────────────────────────────────────


def _video_url(word: str) -> str:
    """Trả URL video mẫu trên HuggingFace cho từ."""
    filename = WORD_VIDEO_MAP.get(word, '')
    return f'{HF_VIDEO_BASE}/{filename}' if filename else ''


# ── Helpers ───────────────────────────────────────────────────────────────────

def _shoulder_width(pose_points: list) -> Optional[float]:
    """Tính khoảng cách 2 vai (index 11, 12). Trả None nếu không đủ data."""
    if not pose_points or len(pose_points) < 13:
        return None
    ls, rs = pose_points[11], pose_points[12]
    if not ls or not rs or len(ls) < 3 or len(rs) < 3:
        return None
    d = float(np.linalg.norm(np.array(ls[:3]) - np.array(rs[:3])))
    return d if d > 0.01 else None


def _has_hand(frame: dict) -> bool:
    """Trả True nếu frame có ít nhất 1 điểm tay khác 0."""
    for key in ('l', 'r'):
        pts = frame.get(key)
        if pts and len(pts) >= 5:
            for pt in pts[:5]:
                if pt and any(abs(v) > 1e-4 for v in pt[:3]):
                    return True
    return False


def _validate_sample(frames: list) -> tuple:
    """Kiểm tra chất lượng sample. Returns: (accepted, reason)."""
    if len(frames) < COLLECT_TARGET_FRAMES // 2:
        return False, f'Quá ít frame ({len(frames)}). Hãy ký chậm và rõ hơn.'
    hand_count = sum(1 for f in frames if _has_hand(f))
    if hand_count < MIN_VALID_HAND_FRAMES:
        return False, f'Tay không rõ ({hand_count}/{len(frames)} frames). Đưa tay vào khung hình.'
    return True, 'OK'


async def _recv(ws: WebSocket, timeout: float = MSG_TIMEOUT) -> Optional[dict]:
    """Nhận 1 JSON message. Trả None nếu timeout hoặc parse lỗi."""
    try:
        data = await asyncio.wait_for(ws.receive_text(), timeout=timeout)
        return json.loads(data)
    except (asyncio.TimeoutError, json.JSONDecodeError):
        return None


def _cleanup_samples(manager: UserEnrollmentManager, user_id: str):
    import shutil
    from pathlib import Path
    from app.utils.path_safety import resolve_within, safe_path_segment

    try:
        safe_uid = safe_path_segment(user_id, 'user_id')
        samples_dir = resolve_within(Path(manager.cfg.user_profile_dir), safe_uid, 'samples')
    except ValueError as exc:
        logger.warning('Skipping sample cleanup for unsafe user_id=%r: %s', user_id, exc)
        return
    if samples_dir.exists():
        shutil.rmtree(samples_dir)
        logger.info(f'  🧹 Cleaned samples for {safe_uid} (session aborted)')


async def _wait_for_start(ws: WebSocket):
    """
    Chờ FE gửi {type:"start"}. Mọi message khác đều reset timeout (keepalive).
    Returns: 'start' | 'next' | 'stop' | None (timeout)
    """
    while True:
        msg = await _recv(ws, timeout=MSG_TIMEOUT)
        if msg is None:
            return None  # timeout
        ctrl = msg.get('type')
        if ctrl in ('start', 'next', 'stop'):
            return ctrl
        # Bất kỳ message nào khác (landmark, keepalive) → reset timeout, tiếp tục chờ


async def _collect_frames(ws: WebSocket, target: int):
    """
    Thu `target` frames từ FE. Per-message timeout — mỗi message reset timer.
    FE có thể gửi {type:"next"} hoặc {type:"stop"} bất cứ lúc nào.

    Returns: (frames: list | None, control: None | 'next' | 'stop')
    """
    frames = []

    while len(frames) < target:
        msg = await _recv(ws, timeout=MSG_TIMEOUT)
        if msg is None:
            return None, None  # timeout — không nhận được gì trong MSG_TIMEOUT giây

        ctrl = msg.get('type')
        if ctrl in ('next', 'stop'):
            return frames, ctrl

        if msg.get('p'):  # landmark frame hợp lệ
            frames.append(msg)
        # Nếu không có 'p' (keepalive) → vẫn reset timeout, tiếp tục vòng lặp

    return frames, None


# ── WS 1: Calibrate ───────────────────────────────────────────────────────────

@router.websocket('/ws/enrollment/calibrate')
async def ws_calibrate(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None, description='Clerk JWT (legacy fallback; prefer first-frame auth)'),
    region: str = Query(..., description='bac | nam | trung'),
):
    """
    Step 1: Đo shoulder width từ pose landmarks.

    FE stream liên tục {p: [33 điểm pose]}.
    Server thu đủ 60 frames hợp lệ → tính shoulder_width_mean → đóng 1000.
    """
    await websocket.accept()

    resolved_token = await resolve_ws_token(websocket, query_token=token)
    if not resolved_token:
        await websocket.send_json({'type': 'error', 'message': 'Missing authentication token'})
        await websocket.close(code=4001, reason='Missing authentication token')
        return

    try:
        payload = verify_clerk_token(resolved_token)
        user_id = extract_user_id(payload)
    except Exception as e:
        await websocket.send_json({'type': 'error', 'message': str(e)})
        await websocket.close(code=4001, reason=str(e)[:123])
        return

    if region not in ('bac', 'nam', 'trung'):
        await websocket.send_json({'type': 'error', 'message': f'Invalid region: {region}'})
        await websocket.close(code=4002, reason=f'Invalid region: {region}')
        return

    await websocket.send_json({
        'type'          : 'ready',
        'instruction'   : 'Hãy đứng tự nhiên, để camera thấy rõ vai và tay của bạn.',
        'target_frames' : CALIBRATE_TARGET_FRAMES,
    })

    shoulder_widths = []

    try:
        while len(shoulder_widths) < CALIBRATE_TARGET_FRAMES:
            msg = await _recv(websocket, timeout=MSG_TIMEOUT)
            if msg is None:
                await websocket.close(code=4008, reason='Timeout')
                return

            # Mọi message đều reset timeout (keepalive)
            sw = _shoulder_width(msg.get('p'))
            if sw is None:
                continue

            shoulder_widths.append(sw)

            if len(shoulder_widths) % 15 == 0:
                await websocket.send_json({
                    'type'    : 'progress',
                    'progress': len(shoulder_widths),
                    'total'   : CALIBRATE_TARGET_FRAMES,
                })

        sw_mean = float(np.mean(shoulder_widths))
        sw_std  = float(np.std(shoulder_widths))

        manager = get_enrollment_manager()
        profile = manager.get_profile(user_id) or UserProfile(user_id=user_id, region=region)
        profile.user_id             = user_id
        profile.region              = region
        profile.shoulder_width_mean = sw_mean
        profile.shoulder_width_std  = sw_std
        profile.is_calibrated       = True
        profile.calibrated_at       = time.strftime('%Y-%m-%d %H:%M:%S')
        manager.save_profile(user_id, profile)

        logger.info(f'✅ Calibrated {user_id}: sw={sw_mean:.4f} ± {sw_std:.4f}')

        await websocket.send_json({
            'type'               : 'done',
            'user_id'            : user_id,
            'region'             : region,
            'shoulder_width_mean': sw_mean,
            'message'            : 'Calibration thành công!',
        })
        await websocket.close(code=1000)

    except WebSocketDisconnect:
        logger.info(f'Calibrate disconnected: {user_id}')


# ── WS 2: Fine-tune ───────────────────────────────────────────────────────────

@router.websocket('/ws/enrollment/finetune')
async def ws_finetune(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None, description='Clerk JWT (legacy fallback; prefer first-frame auth)'),
):
    """
    Step 2: Thu mẫu ký từng từ + fine-tune.

    Protocol:
      Server → {type:"instruction", word, attempt, video_url, ...}
      FE     → hiển thị video mẫu, user xem xong ấn nút
      FE     → {type:"start"}  (bắt đầu gửi landmarks)
      FE     ← stream {p,l,r,t} liên tục
      Server   thu đủ COLLECT_TARGET_FRAMES → validate
      Server → {type:"next", accepted:true}   → FE chuyển sang từ tiếp
           hoặc {type:"retry", reason:"..."}  → FE ký lại
      ...
      Server → {type:"finetuning"}
      Server → {type:"done"} + close(1000)

    Keepalive: Mọi message đều reset timeout. FE gửi bất kỳ gì đều giữ connection sống.
    """
    await websocket.accept()

    resolved_token = await resolve_ws_token(websocket, query_token=token)
    if not resolved_token:
        await websocket.send_json({'type': 'error', 'message': 'Missing authentication token'})
        await websocket.close(code=4001, reason='Missing authentication token')
        return

    try:
        payload = verify_clerk_token(resolved_token)
        user_id = extract_user_id(payload)
    except Exception as e:
        await websocket.send_json({'type': 'error', 'message': str(e)})
        await websocket.close(code=4001, reason=str(e)[:123])
        return

    manager = get_enrollment_manager()
    profile = manager.get_profile(user_id)

    if not profile or not profile.is_calibrated:
        await websocket.send_json({'type': 'error', 'message': 'User chưa calibrate. Chạy /ws/enrollment/calibrate trước.'})
        await websocket.close(code=4003, reason='User chua calibrate')
        return

    words = EnrollmentConfig().sample_words

    await websocket.send_json({
        'type'              : 'ready',
        'words'             : words[:MAX_WORDS],
        'attempts_per_word' : ATTEMPTS_PER_WORD,
        'min_words_required': MIN_WORDS_REQUIRED,
    })

    completed       = 0   # tổng samples đã lưu
    words_with_data = 0   # số từ có ít nhất 1 sample hợp lệ

    try:
        for word_idx, word in enumerate(words):
            # Đã đủ 3 từ → dừng
            if words_with_data >= MIN_WORDS_REQUIRED:
                break
            # Đã thử tối đa 5 từ → dừng
            if word_idx >= MAX_WORDS:
                break

            attempt     = 0
            retry_count = 0
            word_saved  = False

            while attempt < ATTEMPTS_PER_WORD:

                # 1. Gửi instruction + video URL cho FE
                await websocket.send_json({
                    'type'          : 'instruction',
                    'word'          : word,
                    'attempt'       : attempt + 1,
                    'total_attempts': ATTEMPTS_PER_WORD,
                    'completed'     : completed,
                    'words_done'    : words_with_data,
                    'words_needed'  : MIN_WORDS_REQUIRED,
                    'video_url'     : _video_url(word),
                    'message'       : f"Hãy ký từ '{word.upper()}' (lần {attempt + 1}/{ATTEMPTS_PER_WORD})",
                })

                # 2. Chờ FE gửi {type:"start"} — keepalive giữ connection sống
                ctrl = await _wait_for_start(websocket)
                if ctrl is None:
                    await websocket.send_json({'type': 'error', 'message': 'Timeout.'})
                    await websocket.close(code=4008, reason='Timeout')
                    return
                if ctrl == 'stop':
                    # FE muốn dừng → nhảy thẳng sang fine-tune
                    words_with_data = MIN_WORDS_REQUIRED  # force break outer loop
                    break
                if ctrl == 'next':
                    logger.info(f'  ⏭️  FE skipped {word}')
                    break  # sang từ tiếp

                # 3. Thu frames — per-message timeout, keepalive reset
                frames, ctrl = await _collect_frames(websocket, target=COLLECT_TARGET_FRAMES)

                if frames is None:
                    await websocket.send_json({'type': 'error', 'message': 'Timeout.'})
                    await websocket.close(code=4008, reason='Timeout')
                    return

                if ctrl == 'stop':
                    words_with_data = MIN_WORDS_REQUIRED
                    break
                if ctrl == 'next':
                    logger.info(f'  ⏭️  FE skipped {word} attempt {attempt+1}')
                    break

                # 4. Validate chất lượng
                accepted, reason = _validate_sample(frames)

                if not accepted:
                    retry_count += 1
                    if retry_count >= MAX_RETRIES_PER_ATTEMPT:
                        logger.warning(f'  ⚠️  Auto-skip {word} after {retry_count} retries')
                        await websocket.send_json({
                            'type'    : 'next',
                            'accepted': False,
                            'word'    : word,
                            'attempt' : attempt + 1,
                            'skipped' : True,
                            'message' : f'Bỏ qua "{word}" sau {retry_count} lần thử.',
                        })
                        attempt    += 1
                        retry_count = 0
                        await asyncio.sleep(0.5)
                        await websocket.send_json({
                            'type'        : 'retry',
                            'word'        : word,
                            'attempt'     : attempt + 1,
                            'retry_count' : retry_count,
                            'retries_left': MAX_RETRIES_PER_ATTEMPT - retry_count,
                            'reason'      : reason,
                            'message'     : f'Mẫu chưa đạt: {reason}. Còn {MAX_RETRIES_PER_ATTEMPT - retry_count} lần thử.',
                        })
                        await asyncio.sleep(0.5)
                    continue

                # 5. Accept → lưu sample
                manager.save_sample(user_id, word, frames)
                completed  += 1
                attempt    += 1
                retry_count = 0
                word_saved  = True

                logger.info(f'  ✅ Saved: {user_id}/{word} attempt {attempt}')

                await websocket.send_json({
                    'type'      : 'next',
                    'accepted'  : True,
                    'word'      : word,
                    'attempt'   : attempt,
                    'completed' : completed,
                    'words_done': words_with_data + (1 if word_saved else 0),
                    'message'   : f'✅ Mẫu "{word}" lần {attempt} đã lưu.',
                })
                
                await asyncio.sleep(0.5)

            if word_saved:
                words_with_data += 1

        # ── Fine-tune ────────────────────────────────────────────────────────
        all_samples = manager.get_collected_samples(user_id)
        if not all_samples:
            await websocket.send_json({'type': 'error', 'message': 'Không có mẫu nào hợp lệ.'})
            await websocket.close(code=4009, reason='No samples')
            return

        await websocket.send_json({
            'type'   : 'finetuning',
            'message': 'Đang học mô hình cá nhân hoá... (~1-3 phút)',
        })

        word_frames: dict = {}
        for w, sample_path in all_samples:
            with open(sample_path, encoding='utf-8') as f:
                word_frames.setdefault(w, []).append(json.load(f))

        import concurrent.futures
        from app.routers.enrollment import _finetune_from_landmarks

        loop = asyncio.get_event_loop()
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            model_path = await loop.run_in_executor(
                pool,
                lambda: _finetune_from_landmarks(manager, user_id, word_frames),
            )

        logger.info(f'✅ Fine-tune done: {user_id} → {model_path}')

        await websocket.send_json({
            'type'         : 'done',
            'user_id'      : user_id,
            'model_path'   : model_path,
            'words_trained': list(word_frames.keys()),
            'message'      : 'Fine-tune hoàn tất! Model sẵn sàng.',
        })
        await websocket.close(code=1000)

    except WebSocketDisconnect:
        _cleanup_samples(manager, user_id)
        logger.info(f'Finetune disconnected mid-session: {user_id} — samples cleared')

    except Exception as e:
        logger.error(f'Finetune error ({user_id}): {e}', exc_info=True)
        _cleanup_samples(manager, user_id)
        try:
            await websocket.send_json({'type': 'error', 'message': str(e)})
        except Exception as send_exc:
            logger.debug('Failed to send finetune WS error payload: %s', send_exc)
        try:
            await websocket.close(code=1011, reason=str(e)[:123])
        except Exception as close_exc:
            logger.debug('Failed to close finetune WS: %s', close_exc)
