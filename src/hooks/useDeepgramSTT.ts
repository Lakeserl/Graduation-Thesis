'use client';

import { useMediaDevicesContext } from '@/components/context/MediaDevicesContext';
import { getDeepgramAPIKey } from '@/lib/api';
import {
	createClient,
	LiveClient,
	LiveTranscriptionEvents,
	type LiveSchema,
	type LiveTranscriptionEvent,
} from '@deepgram/sdk';
import { useCallback, useEffect, useRef, useState } from 'react';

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

/** Connection status of the Deepgram live transcription WebSocket. */
export type STTStatus = 'idle' | 'connecting' | 'connected';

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
	// 1000 ms of silence before finalising an utterance — suits Vietnamese
	// which has natural short pauses between tonal syllables.
	utterance_end_ms: 1000,
	vad_events: true,
	// 300 ms endpointing balances responsiveness with tonal accuracy.
	endpointing: 300,
	// Raw uncompressed PCM — no codec artifacts, explicit sample rate,
	// and what Deepgram recommends for browser live streaming.
	encoding: 'linear16',
	sample_rate: 16000,
	channels: 1,
	punctuate: true,
};

// ─── Token fetcher ────────────────────────────────────────────────────────────

async function fetchDeepgramToken(): Promise<string> {
	const res = await getDeepgramAPIKey();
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
}: UseDeepgramSTTOptions): { status: STTStatus } {
	const [status, setStatus] = useState<STTStatus>('idle');

	// Refs to avoid stale closures inside AudioContext / Deepgram callbacks.
	const connectionRef = useRef<LiveClient | null>(null);
	const audioCtxRef = useRef<AudioContext | null>(null);
	const processorRef = useRef<AudioWorkletNode | null>(null);
	const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null);
	const keepAliveRef = useRef<ReturnType<typeof setInterval> | null>(null);
	const onTranscriptRef = useRef(onTranscript);
	// Ref mirror of micEnabled — readable inside onaudioprocess without
	// causing stale-closure issues or re-creating the AudioContext on toggle.
	const micEnabledRef = useRef<boolean | null>(null);

	const { micEnabled } = useMediaDevicesContext();

	useEffect(() => {
		onTranscriptRef.current = onTranscript;
	}, [onTranscript]);

	useEffect(() => {
		micEnabledRef.current = micEnabled;
	}, [micEnabled]);

	// ── Teardown helper (only touches refs — no setState) ──────────────────────

	const teardown = useCallback(() => {
		if (keepAliveRef.current) {
			clearInterval(keepAliveRef.current);
			keepAliveRef.current = null;
		}

		if (processorRef.current) {
			try {
				processorRef.current.port.onmessage = null;
				processorRef.current.disconnect();
			} catch {
				// Already disconnected
			}
			processorRef.current = null;
		}

		if (sourceRef.current) {
			try {
				sourceRef.current.disconnect();
			} catch {
				// Already disconnected
			}
			sourceRef.current = null;
		}

		if (audioCtxRef.current) {
			try {
				void audioCtxRef.current.close();
			} catch {
				// Already closed
			}
			audioCtxRef.current = null;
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
			setStatus('idle');
			return;
		}

		setStatus('connecting');
		let cancelled = false;

		const connect = async () => {
			try {
				const token = await fetchDeepgramToken();
				if (cancelled) return;

				// Pre-load the AudioWorklet module before opening the Deepgram
				// WebSocket so the processor node is ready the moment Open fires.
				// AudioWorkletNode replaces the deprecated ScriptProcessorNode and
				// runs audio processing off the main thread.
				const audioCtx = new AudioContext({ sampleRate: 16000 });
				try {
					await audioCtx.audioWorklet.addModule('/pcm-processor.js');
				} catch (err) {
					void audioCtx.close();
					throw new Error(`Failed to load PCM AudioWorklet: ${String(err)}`);
				}
				if (cancelled) {
					void audioCtx.close();
					return;
				}
				audioCtxRef.current = audioCtx;

				const audioOnlyStream = new MediaStream([audioTrack]);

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
					setStatus('connected');

					// ── Keep-alive pings (prevents 30 s idle timeout) ──────────
					keepAliveRef.current = setInterval(() => {
						try {
							conn.keepAlive();
						} catch {
							// Connection may have been closed
						}
					}, 10_000);

					// ── Stream raw PCM via AudioWorkletNode ────────────────────────
					// AudioContext at 16 kHz — the browser automatically resamples
					// from the device's native rate (usually 48 kHz). The worklet
					// runs Float32→Int16 conversion off the main thread and posts
					// the Int16 buffer back here for forwarding to Deepgram.
					const source = audioCtx.createMediaStreamSource(audioOnlyStream);
					sourceRef.current = source;

					const workletNode = new AudioWorkletNode(audioCtx, 'pcm-processor');
					processorRef.current = workletNode;

					workletNode.port.onmessage = (event: MessageEvent<ArrayBuffer>) => {
						if (!connectionRef.current) return;
						// Respect mic-mute inline — avoids needing to pause/resume
						// the AudioContext and keeps the ref always in sync.
						if (micEnabledRef.current === false) return;
						connectionRef.current.send(event.data);
					};

					source.connect(workletNode);
					// Must connect to destination to keep the node graph alive.
					workletNode.connect(audioCtx.destination);

					console.log(
						'[DeepgramSTT] Connected — streaming PCM linear16 at 16 kHz via AudioWorklet'
					);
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
						setStatus('idle');
					}
				});

				conn.addListener(LiveTranscriptionEvents.Error, (err: unknown) => {
					console.error('[DeepgramSTT] WebSocket error:', err);
					if (!cancelled) {
						teardown();
						setStatus('idle');
					}
				});
			} catch (err) {
				console.error('[DeepgramSTT] Failed to connect:', err);
				if (!cancelled) {
					teardown();
					setStatus('idle');
				}
			}
		};

		connect();

		return () => {
			cancelled = true;
			teardown();
			setStatus('idle');
		};
	}, [enabled, stream, model, language, teardown]);
	// Mute/unmute is handled inline inside onaudioprocess via micEnabledRef.
	// No separate effect needed — toggling micEnabled only updates the ref.

	return { status };
}
