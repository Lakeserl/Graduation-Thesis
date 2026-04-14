'use client';

import { useMediaDevicesContext } from '@/components/context/MediaDevicesContext';
import {
	createClient,
	LiveClient,
	LiveTranscriptionEvents,
	type LiveSchema,
	type LiveTranscriptionEvent,
} from '@deepgram/sdk';
import { useCallback, useEffect, useRef } from 'react';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface DeepgramTranscript {
	/** The transcribed text for this segment. */
	text: string;
	/** Whether Deepgram considers this utterance finalised. */
	isFinal: boolean;
	/** Whether the speaker has finished speaking (end-of-turn). */
	speechFinal: boolean;
}

export type TranscriptCallback = (transcript: DeepgramTranscript) => void;

export interface UseDeepgramSTTOptions {
	/** The local MediaStream that contains the user's audio track. */
	stream: MediaStream | null;
	/** Master on/off toggle — mirrors `callingConfig.speechToTextEnabled`. */
	enabled: boolean;
	/** Called every time a new (interim or final) transcript arrives. */
	onTranscript?: TranscriptCallback;
	/** Deepgram model to use. Defaults to `"nova-2"`. */
	model?: string;
	/** Language code. Defaults to `"vi"` (Vietnamese). */
	language?: string;
}

// ─── Deepgram live transcription options ──────────────────────────────────────

const BASE_LIVE_OPTIONS: LiveSchema = {
	model: 'nova-3',
	language: 'vi',
	smart_format: true,
	interim_results: true,
	utterance_end_ms: 1500,
	vad_events: true,
	encoding: 'linear16',
	sample_rate: 48000,
	channels: 1,
};

// ─── Token fetcher ────────────────────────────────────────────────────────────

async function fetchDeepgramToken(): Promise<string> {
	const res = await fetch('/api/deepgram/token', { cache: 'no-store' });
	if (!res.ok) {
		throw new Error(`Failed to fetch Deepgram token: ${res.status}`);
	}
	const { data } = await res.json();
	console.log('Fetched Deepgram token:', data);
	// In dev mode the API returns { key }, in production { token }.
	return data?.key ?? data?.token ?? '';
}

// ─── Hook ─────────────────────────────────────────────────────────────────────

/**
 * Connects to Deepgram's live transcription service when `enabled` is `true`
 * **and** the provided `stream` contains at least one active audio track.
 *
 * Audio data is captured via a `MediaRecorder` attached to the stream and
 * forwarded to Deepgram over WebSocket.  Every interim / final transcript is
 * delivered through the `onTranscript` callback so the caller can forward it
 * over the P2P data channel.
 *
 * The connection is torn down automatically when:
 * - `enabled` flips to `false`
 * - the `stream` becomes `null` or loses its audio track
 * - the component unmounts
 */
export function useDeepgramSTT({
	stream,
	enabled,
	onTranscript,
	model,
	language,
}: UseDeepgramSTTOptions): void {
	// Refs to avoid stale closures inside MediaRecorder / Deepgram callbacks.
	const connectionRef = useRef<LiveClient | null>(null);
	const recorderRef = useRef<MediaRecorder | null>(null);
	const keepAliveRef = useRef<ReturnType<typeof setInterval> | null>(null);
	const onTranscriptRef = useRef(onTranscript);

	const { micEnabled } = useMediaDevicesContext();

	useEffect(() => {
		onTranscriptRef.current = onTranscript;
	}, [onTranscript]);

	// ── Teardown helper (only touches refs — no setState) ──────────────────────

	const teardown = useCallback(() => {
		if (keepAliveRef.current) {
			clearInterval(keepAliveRef.current);
			keepAliveRef.current = null;
		}

		if (recorderRef.current) {
			try {
				recorderRef.current.stop();
			} catch {
				// Already stopped
			}
			recorderRef.current = null;
		}

		if (connectionRef.current) {
			try {
				connectionRef.current.requestClose();
			} catch {
				// Already closed
			}
			connectionRef.current = null;
		}

		console.log('[DeepgramSTT] Connection closed');
	}, []);

	// ── Main effect — connect / disconnect ─────────────────────────────────────

	useEffect(() => {
		// Guard: nothing to do when disabled or no audio track available.
		const audioTrack = stream?.getAudioTracks()[0];
		console.log(
			'[DeepgramSTT] Effect triggered — enabled:',
			enabled,
			'audio track:',
			audioTrack
		);
		if (!enabled || !stream || !audioTrack) {
			// Tear down any existing connection when the guard fails.
			// teardown() only mutates refs — no setState calls.
			teardown();
			return;
		}

		let cancelled = false;

		const connect = async () => {
			try {
				const token = await fetchDeepgramToken();
				if (cancelled) return;

				const deepgram = createClient(token);

				const liveOptions: LiveSchema = {
					...BASE_LIVE_OPTIONS,
					...(model ? { model } : {}),
					...(language ? { language } : {}),
				};

				const conn = deepgram.listen.live(liveOptions);

				conn.addListener(LiveTranscriptionEvents.Open, () => {
					if (cancelled) {
						conn.requestClose();
						return;
					}

					connectionRef.current = conn;

					// ── Keep-alive pings (prevents 30 s idle timeout) ──────────
					keepAliveRef.current = setInterval(() => {
						try {
							conn.keepAlive();
						} catch {
							// Connection may have been closed
						}
					}, 10_000);

					// ── Pipe audio from the stream into Deepgram ───────────────
					// Create a new stream containing only the audio track so the
					// MediaRecorder doesn't try to encode video.
					const audioOnlyStream = new MediaStream([audioTrack]);

					const recorder = new MediaRecorder(audioOnlyStream, {
						mimeType: 'audio/webm;codecs=opus',
					});

					console.log('[DeepgramSTT] Connected and streaming audio');

					recorder.ondataavailable = (e: BlobEvent) => {
						if (e.data.size > 0 && connectionRef.current) {
							console.log('[DeepgramSTT] Sending audio chunk, size:', e.data);
							connectionRef.current.send(e.data);
						}
					};

					recorder.start(250); // Send audio chunks every 250 ms
					recorderRef.current = recorder;

					// If the track is initially muted, start in paused state to avoid sending silence.
					if (!audioTrack.enabled || micEnabled === false) {
						recorder.pause();
						console.log(
							'[DeepgramSTT] Audio track is initially muted — starting in paused state'
						);
					}
				});

				conn.addListener(
					LiveTranscriptionEvents.Transcript,
					(data: LiveTranscriptionEvent) => {
						const alt = data.channel?.alternatives?.[0];
						if (!alt) return;

						const text = alt.transcript ?? '';
						if (text === '') return;

						onTranscriptRef.current?.({
							text,
							isFinal: !!data.is_final,
							speechFinal: !!data.speech_final,
						});
					}
				);

				conn.addListener(LiveTranscriptionEvents.Close, () => {
					if (!cancelled) {
						teardown();
					}
				});

				conn.addListener(LiveTranscriptionEvents.Error, (err: unknown) => {
					console.error('[DeepgramSTT] WebSocket error:', err);
					if (!cancelled) {
						teardown();
					}
				});
			} catch (err) {
				console.error('[DeepgramSTT] Failed to connect:', err);
				if (!cancelled) {
					teardown();
				}
			}
		};

		connect();

		return () => {
			cancelled = true;
			teardown();
		};
	}, [enabled, stream, model, language, teardown]);

	// ── Respond to audio track becoming enabled/disabled mid-call ───────────────

	useEffect(() => {
		if (!enabled || !stream) return;
		const audioTrack = stream.getAudioTracks()[0];
		if (!audioTrack) return;

		// When the track is muted (user toggled mic off), pause sending.
		// When un-muted, resume.
		const handleMute = () => {
			if (recorderRef.current && recorderRef.current.state === 'recording') {
				recorderRef.current.pause();
				console.log('[DeepgramSTT] Audio track muted — pausing transcription');
			}
		};
		const handleUnmute = () => {
			if (recorderRef.current && recorderRef.current.state === 'paused') {
				recorderRef.current.resume();
				console.log(
					'[DeepgramSTT] Audio track unmuted — resuming transcription'
				);
			}
		};
		if (audioTrack.enabled && micEnabled) {
			handleUnmute();
		} else {
			handleMute();
		}
	}, [micEnabled, enabled, stream]);
}
