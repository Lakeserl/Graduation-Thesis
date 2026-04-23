'use client';

import { useMediaDevicesContext } from '@/components/context/MediaDevicesContext';
import { type DeepgramTranscript } from '@/hooks/useDeepgramSTT';
import { VSLWord } from '@/hooks/useVSLLandmarks';
import { acceptVideoCall, cancelVideoCall, declineVideoCall } from '@/lib/api';
import {
	audioMediaConfig,
	fullNameParser,
	optimizeOpusSdp,
	videoMediaConfig,
} from '@/lib/utilities';
import {
	disconnectSocket,
	initSocket,
	sendGateway,
} from '@/lib/utilities/socketClient';
import { PeerData } from '@/types';
import {
	CallIncomingData,
	CallOutgoingData,
	GatewayOpcode,
	ServerToClientPayload,
} from '@/websocket/protocol';
import { useAuth } from '@clerk/nextjs';
import {
	createContext,
	useCallback,
	useContext,
	useEffect,
	useRef,
	useState,
} from 'react';
import Peer, { SignalData } from 'simple-peer';
import { Socket } from 'socket.io-client';
import { toast } from '../ui/display/Toast';
import { CallingNotification } from '../ui/features/CallingComponents/CallingNotification';
import { StartCalling } from '../ui/features/CallingComponents/StartCalling';
import { VideoCalling } from '../ui/features/CallingComponents/VideoCalling';

interface SocketContextValue {
	socket: Socket | null;
	incomingCall: CallIncomingData | null;
	outgoingCall: CallOutgoingData | null;
	setIncomingCall: (data: CallIncomingData | null) => void;
	setOutgoingCall: (data: CallOutgoingData | null) => void;
	/**
	 * Blocking from interaction with accept, reject, cancel buttons etc...
	 */
	setIsActingCall: (acting: boolean) => void;
	setIsCallAccepted: (status: boolean) => void;
	/**
	 * The local media stream obtained from getUserMedia, stored here
	 * for easy access across components without prop drilling or Redux.
	 */
	localStream: MediaStream | null;
	/** The active WebRTC peer (null when no call is in progress). */
	peer: PeerData | null;
	onCallAccepted: (data: { callLogId: string }) => void;
	onCalleeReceivedSignal: (data: {
		callLogId: string;
		sdp: SignalData;
	}) => void;
	onCallerReceivedAnswer: (data: {
		callLogId: string;
		sdp: SignalData;
	}) => void;
}

const SocketContext = createContext<SocketContextValue | null>(null);

export function SocketProvider({ children }: { children: React.ReactNode }) {
	const { getToken, isSignedIn } = useAuth();
	const { selectedMicId, selectedCamId, micEnabled, camEnabled } =
		useMediaDevicesContext();
	const [socket, setSocket] = useState<Socket | null>(null);
	const activeRef = useRef(true);
	const heartbeatRef = useRef<ReturnType<typeof setInterval> | null>(null);
	// Handle incoming calls with a dedicated piece of state in the context
	// so it can be easily accessed by any component without prop drilling or Redux.
	const [incomingCall, setIncomingCall] = useState<CallIncomingData | null>(
		null
	);
	const [outgoingCall, setOutgoingCall] = useState<CallOutgoingData | null>(
		null
	);
	const [isActingCall, setIsActingCall] = useState(false);
	const [isCallAccepted, setIsCallAccepted] = useState(false);
	const [localStream, setLocalStream] = useState<MediaStream | null>(null);
	// Ref mirror of localStream — ensures handleHangUp always sees the
	// current stream even when invoked from a stale closure (e.g. peer 'close').
	const localStreamRef = useRef<MediaStream | null>(null);
	// Peer
	const [peer, setPeer] = useState<PeerData | null>(null);
	// Ref to the raw simple-peer instance — used to forward trickle ICE
	// candidates that arrive while the async peer-creation is still in flight
	// (before setPeer has committed to state).
	const peerRef = useRef<Peer.Instance | null>(null);
	// Queue for ICE candidates that arrive before the callee peer is ready.
	const pendingIceCandidates = useRef<SignalData[]>([]);
	// Set to true once the data channel is open — stops further signaling.
	const peerConnected = useRef(false);
	// Remote peer's mic/cam enabled state — updated via data channel messages.
	const [remoteMediaState, setRemoteMediaState] = useState({
		micEnabled: true,
		camEnabled: true,
	});

	// User camera
	const getMediaStream = useCallback(async () => {
		try {
			const stream = await navigator.mediaDevices.getUserMedia({
				audio: audioMediaConfig(selectedMicId),
				video: videoMediaConfig(selectedCamId),
			});

			if (micEnabled === false)
				stream.getAudioTracks().forEach((t) => (t.enabled = false));
			if (camEnabled === false)
				stream.getVideoTracks().forEach((t) => (t.enabled = false));

			setLocalStream(stream);
			localStreamRef.current = stream;
			return stream;
		} catch (error) {
			console.error('Failed to get media stream:', error);
			toast.error(
				'Failed to access camera and microphone. Please check permissions and try again.'
			);
			setLocalStream(null);
			localStreamRef.current = null;
			return null;
		}
	}, [setLocalStream, selectedMicId, selectedCamId, micEnabled, camEnabled]);

	const handleHangUp = useCallback(() => {
		if (peerRef.current) {
			peerRef.current.destroy();
		}
		peerRef.current = null;
		setPeer(null);
		pendingIceCandidates.current = [];
		peerConnected.current = false;
		// Use the ref to always access the current stream, even from stale closures.
		const stream = localStreamRef.current;
		if (stream) {
			stream.getTracks().forEach((track) => track.stop());
		}
		localStreamRef.current = null;

		// Send packet to server to notify that the call has ended.
		const callLogId = incomingCall?.callLogId || outgoingCall?.callLogId;
		if (callLogId) {
			console.log(
				`[SocketContext] Hanging up call with callLogId ${callLogId}...`
			);
			sendGateway({
				op: GatewayOpcode.CALL_ACTION,
				t: 'CALL_END',
				d: {
					callLogId: callLogId,
				},
			});
		}

		setLocalStream(null);
		// Let's CALL_ENDED event handle the below state.
		// setIncomingCall(null);
		// setOutgoingCall(null);
		// setIsActingCall(false);
		// setIsCallAccepted(false);
		setRemoteMediaState({ micEnabled: true, camEnabled: true });
	}, [incomingCall, outgoingCall]);

	// Handle accepting an incoming call. This will be passed down to the CallingNotification
	const handleAcceptCall = useCallback(async () => {
		setIsActingCall(true);
		try {
			if (!socket?.id || !incomingCall) return;

			const res = await acceptVideoCall(
				incomingCall.caller.userId,
				incomingCall.callLogId,
				socket.id
			);
			const data = await res.json();
			if (!res.ok || !data.success) {
				throw new Error(data.message || 'Failed to accept video call');
			}
		} catch (error) {
			console.error(error);
			toast.error((error as Error)?.message);
		}
	}, [socket, incomingCall]);
	// Handle rejecting an incoming call. This will be passed down to the CallingNotification
	const handleRejectCall = useCallback(
		async (snooze?: number) => {
			setIsActingCall(true);
			try {
				if (!socket?.id || !incomingCall) return;

				const res = await declineVideoCall(
					incomingCall.caller.userId,
					incomingCall.callLogId,
					snooze
				);
				const data = await res.json();
				if (!res.ok || !data.success) {
					throw new Error(data.message || 'Failed to decline video call');
				}
			} catch (error) {
				console.error(error);
				toast.error((error as Error)?.message);
			}
		},
		[socket, incomingCall]
	);
	// Handle cancelling an outgoing call. This will be passed down to the StartCalling component
	const handleCancelCall = useCallback(async () => {
		setIsActingCall(true);
		try {
			if (!socket?.id || !outgoingCall) return;

			// We can reuse the declineVideoCall API for cancellation since the server handles them similarly
			const res = await cancelVideoCall(
				outgoingCall.callee.userId,
				outgoingCall.callLogId
			);
			const data = await res.json();
			if (!res.ok || !data.success) {
				throw new Error(data.message || 'Failed to cancel video call');
			}
		} catch (error) {
			console.error(error);
			toast.error((error as Error)?.message);
		}
	}, [socket, outgoingCall]);

	const createPeer = useCallback(
		(isInitiator: boolean, stream?: MediaStream) => {
			if (!socket) return null;

			const iceServers: RTCIceServer[] = [
				{
					urls: [
						'stun:stun.l.google.com:19302',
						'stun:stun1.l.google.com:19302',
						'stun:stun2.l.google.com:19302',
						'stun:stun3.l.google.com:19302',
						'stun:stun4.l.google.com:19302',
					],
				},
			];

			const peer = new Peer({
				initiator: isInitiator,
				trickle: true,
				stream,
				config: { iceServers },
				sdpTransform: optimizeOpusSdp,
			});

			peer.on('stream', (stream) => {
				setPeer((prev) => (prev ? { ...prev, stream } : prev));
			});
			peer.on('error', (err) => {
				console.error('[WebRTC] Peer error:', err);
			});
			peer.on('close', () => {
				console.log('[WebRTC] Peer connection closed, hanging up call');
				handleHangUp();
			});
			peer.once('connect', () => {
				peerConnected.current = true;
				console.log('[WebRTC] Data channel open — peer connected');
				// Broadcast our current mic/cam state so the remote side
				// knows the initial enabled status immediately on connect.
				try {
					peer.send(
						JSON.stringify({
							type: 'MIC_STATE',
							enabled: micEnabled ?? true,
						})
					);
					peer.send(
						JSON.stringify({
							type: 'CAM_STATE',
							enabled: camEnabled ?? true,
						})
					);
				} catch {
					// data channel may not be fully ready yet — ignore
				}
			});

			/* eslint-disable @typescript-eslint/no-explicit-any */
			const rtcPeerConnection: RTCPeerConnection = (peer as any)._pc;
			rtcPeerConnection.onconnectionstatechange = () => {
				const iceState = rtcPeerConnection.iceConnectionState;
				console.log(`[WebRTC] ICE connection state changed: ${iceState}`);
				if (iceState === 'disconnected' || iceState === 'failed') {
					console.log(
						'[WebRTC] ICE connection failed/disconnected, hanging up call'
					);
					handleHangUp();
				}
			};

			return peer;
		},
		[socket, handleHangUp, micEnabled, camEnabled]
	);

	// ── Remote speech-to-text transcript (received via data channel) ─────────
	const [remoteTranscript, setRemoteTranscript] = useState<
		| { type: 'speech'; data: DeepgramTranscript }
		| { type: 'sign'; data: VSLWord }
		| null
	>(null);

	const onNewPeerData = useCallback((raw: Buffer) => {
		try {
			const msg = JSON.parse(Buffer.from(raw).toString());
			if (msg.type === 'MIC_STATE') {
				setRemoteMediaState((prev) => ({
					...prev,
					micEnabled: msg.enabled,
				}));
			} else if (msg.type === 'CAM_STATE') {
				setRemoteMediaState((prev) => ({
					...prev,
					camEnabled: msg.enabled,
				}));
			} else if (msg.type === 'SPEECH_TEXT') {
				setRemoteTranscript({
					type: 'speech',
					data: {
						text: msg.text ?? '',
						isFinal: !!msg.isFinal,
						speechFinal: !!msg.speechFinal,
					},
				});
			} else if (msg.type === 'SIGN_LANGUAGE') {
				setRemoteTranscript({
					type: 'sign',
					data: {
						word: msg.word ?? '',
						confidence: msg.confidence ?? 0,
						timestamp: msg.timestamp ?? Date.now(),
						region: msg.region ?? 'unknown',
					},
				});
			}
		} catch {
			console.log(
				'[WebRTC] Received non-JSON data from callee:',
				Buffer.from(raw).toString()
			);
		}
	}, []);

	// After accepted (both will receive notify), only caller will create peer and
	// send signal then receiver creates peer after receiving the signal, so we can
	const onCallAccepted = useCallback(
		async (data: { callLogId: string }) => {
			if (!socket?.id || !outgoingCall) return;

			// Guard: if we already have a peer, don't create another one.
			// This prevents double-creation when the event fires more than once.
			if (peerRef.current) return;

			console.log(
				`[SocketContext] call accepted for callLogId ${data.callLogId}, creating peer as caller...`
			);

			const stream = await getMediaStream();
			const newPeer = createPeer(true, stream || undefined);
			if (!newPeer) return;
			peerRef.current = newPeer;
			setPeer({ peerConnection: newPeer, stream: undefined });

			newPeer.on('data', onNewPeerData);
			newPeer.on('signal', (signalData: SignalData) => {
				if (peerConnected.current) return;
				console.log(
					`[SocketContext] sending call offer signal for callLogId ${data.callLogId}...`
				);
				sendGateway({
					op: GatewayOpcode.CALL_ACTION,
					t: 'CALL_RECEIVE_OFFER',
					d: {
						callLogId: data.callLogId,
						sdp: signalData,
					},
				});
			});
		},
		[createPeer, socket, outgoingCall, getMediaStream, onNewPeerData]
	);

	const onCalleeReceivedSignal = useCallback(
		async (data: { callLogId: string; sdp: SignalData }) => {
			if (!socket?.id || !incomingCall) return;

			// With trickle ICE the caller sends multiple signals:
			// first the SDP offer, then individual ICE candidates.
			// Only create the peer on the first signal (the offer);
			// subsequent signals are ICE candidates that must be
			// forwarded to the existing peer.

			// If the peer is already created (committed to state), forward directly.
			if (peerRef.current) {
				if (peerConnected.current) return;
				console.log(
					`[SocketContext] forwarding trickle ICE candidate to existing callee peer for callLogId ${data.callLogId}`
				);
				peerRef.current.signal(data.sdp);
				return;
			}

			// If we're already creating the peer (awaiting getMediaStream),
			// queue the ICE candidate for later.
			if (pendingIceCandidates.current.length > 0 || peer) {
				console.log(
					`[SocketContext] queuing trickle ICE candidate for callLogId ${data.callLogId}`
				);
				pendingIceCandidates.current.push(data.sdp);
				return;
			}

			// First signal — mark that creation is in-flight by pushing
			// a sentinel so subsequent calls go to the queue branch above.
			pendingIceCandidates.current.push(data.sdp);

			console.log(
				`[SocketContext] received call offer signal for callLogId ${data.callLogId}, creating peer as callee...`
			);

			const stream = await getMediaStream();
			const newPeer = createPeer(false, stream || undefined);
			if (!newPeer) {
				pendingIceCandidates.current = [];
				return;
			}
			peerRef.current = newPeer;
			setPeer({ peerConnection: newPeer, stream: undefined });

			newPeer.on('data', onNewPeerData);
			newPeer.on('signal', (signalData: SignalData) => {
				if (peerConnected.current) return;
				sendGateway({
					op: GatewayOpcode.CALL_ACTION,
					t: 'CALL_RECEIVE_ANSWER',
					d: {
						callLogId: data.callLogId,
						sdp: signalData,
					},
				});
			});

			// Flush all queued signals (the offer SDP is first,
			// followed by any ICE candidates that arrived while
			// getMediaStream was awaited).
			const queued = pendingIceCandidates.current;
			pendingIceCandidates.current = [];
			for (const sdp of queued) {
				newPeer.signal(sdp);
			}
		},
		// We use peerRef (a ref) instead of the `peer` state to avoid
		// re-creating this callback on every peer change and to prevent
		// race conditions with trickle ICE during the async peer creation.
		// eslint-disable-next-line react-hooks/exhaustive-deps
		[createPeer, socket, incomingCall, getMediaStream, onNewPeerData]
	);

	const onCallerReceivedAnswer = useCallback(
		(data: { callLogId: string; sdp: SignalData }) => {
			if (!peerRef.current || peerConnected.current) return;

			console.log(
				`[SocketContext] received callee signal (trickle ICE) for callLogId ${data.callLogId}, passing to peer`
			);
			// Complete the WebRTC handshake by signaling
			// the answer SDP from callee to the caller peer
			peerRef.current.signal(data.sdp);
		},
		[]
	);

	// ── Media state notification (sent over WebRTC data channel) ─────────────

	/** Called by VideoCalling when the user toggles their microphone on/off. */
	const handleMicEnabledNotify = useCallback((enabled: boolean) => {
		if (!peerRef.current || !peerConnected.current) return;
		try {
			peerRef.current.send(JSON.stringify({ type: 'MIC_STATE', enabled }));
		} catch (err) {
			console.error('[WebRTC] Failed to send MIC_STATE:', err);
		}
	}, []);

	/** Called by VideoCalling when the user toggles their camera on/off. */
	const handleCamEnabledNotify = useCallback((enabled: boolean) => {
		if (!peerRef.current || !peerConnected.current) return;
		try {
			peerRef.current.send(JSON.stringify({ type: 'CAM_STATE', enabled }));
		} catch (err) {
			console.error('[WebRTC] Failed to send CAM_STATE:', err);
		}
	}, []);

	// ── Device switching (replaces the track in-flight) ───────────────────────

	/** Switches the microphone device while a call is active. */
	const handleMicDeviceChange = useCallback(async (deviceId: string) => {
		const stream = localStreamRef.current;
		if (!stream) return;
		try {
			const tempStream = await navigator.mediaDevices.getUserMedia({
				audio: audioMediaConfig(deviceId),
			});
			console.log(
				`[SocketContext] changing microphone device id to ${deviceId}...`
			);
			const [newTrack] = tempStream.getAudioTracks();
			if (!newTrack) return;

			// Preserve the current enabled state
			const [oldTrack] = stream.getAudioTracks();
			newTrack.enabled = oldTrack?.enabled ?? true;

			// Replace in the peer sender (live track swap, no renegotiation)
			if (peerRef.current) {
				/* eslint-disable @typescript-eslint/no-explicit-any */
				const pc = (peerRef.current as any)._pc as RTCPeerConnection;
				const sender = pc.getSenders().find((s) => s.track?.kind === 'audio');
				if (sender) await sender.replaceTrack(newTrack);
			}

			// Build a new MediaStream so React detects the reference change
			// and re-assigns srcObject on the local video element.
			const newStream = new MediaStream();
			newStream.addTrack(newTrack);
			stream.getVideoTracks().forEach((t) => newStream.addTrack(t));

			if (oldTrack) oldTrack.stop();

			localStreamRef.current = newStream;
			setLocalStream(newStream);
			console.log('[SocketContext] microphone device switched successfully');
		} catch (err) {
			console.error('[SocketContext] Failed to switch mic device:', err);
			toast.error('Failed to switch microphone device.');
		}
	}, []);

	/** Switches the camera device while a call is active. */
	const handleCamDeviceChange = useCallback(async (deviceId: string) => {
		const stream = localStreamRef.current;
		if (!stream) return;
		try {
			console.log(
				`[SocketContext] changing camera device id to ${deviceId}...`
			);
			const tempStream = await navigator.mediaDevices.getUserMedia({
				video: videoMediaConfig(deviceId),
			});
			const [newTrack] = tempStream.getVideoTracks();
			if (!newTrack) return;

			const [oldTrack] = stream.getVideoTracks();
			newTrack.enabled = oldTrack?.enabled ?? true;

			if (peerRef.current) {
				/* eslint-disable @typescript-eslint/no-explicit-any */
				const pc = (peerRef.current as any)._pc as RTCPeerConnection;
				const sender = pc.getSenders().find((s) => s.track?.kind === 'video');
				if (sender) await sender.replaceTrack(newTrack);
			}

			const newStream = new MediaStream();
			stream.getAudioTracks().forEach((t) => newStream.addTrack(t));
			newStream.addTrack(newTrack);

			if (oldTrack) oldTrack.stop();

			localStreamRef.current = newStream;
			setLocalStream(newStream);
			console.log('[SocketContext] camera device switched successfully');
		} catch (err) {
			console.error('[SocketContext] Failed to switch cam device:', err);
			toast.error('Failed to switch camera device.');
		}
	}, []);

	// ── Deepgram speech-to-text (sends transcript over P2P data channel) ──────

	/**
	 * Fired every time Deepgram produces an interim or final transcript.
	 * We forward the text to the remote peer over the WebRTC data channel
	 * so they can display it as a subtitle.
	 */
	const handleSpeechTranscript = useCallback(
		(transcript: DeepgramTranscript) => {
			if (!peerRef.current || !peerConnected.current) return;
			try {
				peerRef.current.send(
					JSON.stringify({
						type: 'SPEECH_TEXT',
						text: transcript.text,
						isFinal: transcript.isFinal,
						speechFinal: transcript.speechFinal,
					})
				);
			} catch (err) {
				console.error('[WebRTC] Failed to send SPEECH_TEXT:', err);
			}
		},
		[]
	);

	// ── VSL landmarks (sends recognized sign over P2P data channel) ───────────────

	/**
	 * Fired every time the VSL model recognizes a sign. We forward the
	 * recognized word to the remote peer over the WebRTC data channel
	 * so they can display it as a subtitle.
	 */
	const handleSignLanguageTranscript = useCallback((word: VSLWord) => {
		if (!peerRef.current || !peerConnected.current) return;
		try {
			peerRef.current.send(
				JSON.stringify({
					type: 'SIGN_LANGUAGE',
					word: word.word,
					confidence: word.confidence,
					timestamp: word.timestamp,
					region: word.region,
				})
			);
		} catch (err) {
			console.error('[WebRTC] Failed to send SIGN_LANGUAGE:', err);
		}
	}, []);

	useEffect(() => {
		activeRef.current = true;

		if (!isSignedIn) {
			disconnectSocket();
			// Using queueMicrotask to ensure this runs
			// after any pending state updates in the caller
			queueMicrotask(() => setSocket(null));
			return;
		}

		const connect = async () => {
			try {
				const token = await getToken();
				if (!token || !activeRef.current) return;

				const s = initSocket(token);

				s.on('connect', () => {
					if (activeRef.current) {
						setSocket(s);
						console.log('[SocketContext] connected to gateway');
					}
				});

				s.on('gateway', (payload: ServerToClientPayload) => {
					if (payload.op === GatewayOpcode.HELLO) {
						const { heartbeatInterval } = payload.d;
						if (heartbeatRef.current) clearInterval(heartbeatRef.current);
						heartbeatRef.current = setInterval(() => {
							sendGateway({
								op: GatewayOpcode.HEARTBEAT,
								t: null,
								d: null,
							});
						}, heartbeatInterval);
					}
				});

				s.on('connect_error', (err) => {
					console.error('[SocketContext] connection error:', err.message);
				});

				s.on('disconnect', () => {
					if (heartbeatRef.current) {
						clearInterval(heartbeatRef.current);
						heartbeatRef.current = null;
					}
				});

				s.connect();
			} catch (err) {
				console.error('[SocketContext] failed to obtain Clerk token:', err);
			}
		};

		connect();

		return () => {
			activeRef.current = false;
			if (heartbeatRef.current) {
				clearInterval(heartbeatRef.current);
				heartbeatRef.current = null;
			}
			if (!isSignedIn) {
				setSocket(null);
			}
		};
	}, [isSignedIn, getToken]);

	// Disconnect on unmount
	useEffect(() => {
		return () => {
			if (heartbeatRef.current) {
				clearInterval(heartbeatRef.current);
				heartbeatRef.current = null;
			}
			disconnectSocket();
			setSocket(null);
		};
	}, []);

	return (
		<SocketContext.Provider
			value={{
				socket,
				incomingCall,
				outgoingCall,
				setIncomingCall,
				setOutgoingCall,
				setIsCallAccepted,
				setIsActingCall,
				localStream,
				peer,
				onCallAccepted,
				onCalleeReceivedSignal,
				onCallerReceivedAnswer,
			}}
		>
			<CallingNotification
				callerName={fullNameParser(
					incomingCall?.caller.firstName,
					incomingCall?.caller.lastName
				)}
				callerAvatar={incomingCall?.caller.avatar || ''}
				isOpen={!!incomingCall && !isCallAccepted}
				isLoading={isActingCall}
				onReject={handleRejectCall}
				onAccept={handleAcceptCall}
				onSnooze={(minutes) => handleRejectCall(minutes)}
				onClose={() => {}}
			/>
			<StartCalling
				calleeName={fullNameParser(
					outgoingCall?.callee.firstName,
					outgoingCall?.callee.lastName
				)}
				calleeAvatar={outgoingCall?.callee.avatar || ''}
				isOpen={!!outgoingCall && !isCallAccepted}
				isLoading={isActingCall}
				onEndCall={handleCancelCall}
				onClose={() => {}}
			/>
			<VideoCalling
				isOpen={isCallAccepted}
				localStream={localStream}
				remoteStream={peer?.stream}
				remoteName={
					outgoingCall
						? fullNameParser(
								outgoingCall.callee.firstName,
								outgoingCall.callee.lastName
							)
						: incomingCall
							? fullNameParser(
									incomingCall.caller.firstName,
									incomingCall.caller.lastName
								)
							: ''
				}
				remoteAvatar={
					outgoingCall?.callee.avatar || incomingCall?.caller.avatar || null
				}
				isConnecting={!!peer && !peer.stream}
				onEndCall={handleHangUp}
				onMicDeviceChange={handleMicDeviceChange}
				onCamDeviceChange={handleCamDeviceChange}
				onMicEnabledChange={handleMicEnabledNotify}
				onCamEnabledChange={handleCamEnabledNotify}
				onSpeechTranscript={handleSpeechTranscript}
				onSignLanguageTranscript={handleSignLanguageTranscript}
				remoteTranscript={remoteTranscript}
				remoteMediaState={remoteMediaState}
			/>
			{children}
		</SocketContext.Provider>
	);
}

export function useSocketContext(): SocketContextValue {
	const ctx = useContext(SocketContext);
	if (!ctx) {
		throw new Error('useSocketContext must be used inside SocketProvider');
	}
	return ctx;
}
