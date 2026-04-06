'use client';

import { useMediaDevices } from '@/hooks/useMediaDevices';
import { acceptVideoCall, cancelVideoCall, declineVideoCall } from '@/lib/api';
import { fullNameParser } from '@/lib/utilities';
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
	const { selectedMicId, selectedCamId } = useMediaDevices();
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

	// User camera
	const getMediaStream = useCallback(async () => {
		try {
			const stream = await navigator.mediaDevices.getUserMedia({
				audio: {
					deviceId: selectedMicId ? { exact: selectedMicId } : undefined,
				},
				video: {
					deviceId: selectedCamId ? { exact: selectedCamId } : undefined,
					width: { ideal: 1280 },
					height: { ideal: 720 },
					frameRate: { ideal: 16, max: 30 },
					facingMode: 'user',
				},
			});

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
	}, [setLocalStream, selectedMicId, selectedCamId]);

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
		setLocalStream(null);
		setIncomingCall(null);
		setOutgoingCall(null);
		setIsActingCall(false);
		setIsCallAccepted(false);
	}, []);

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
		[socket, handleHangUp]
	);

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

			newPeer.on('data', (data) => {
				console.log(
					'[WebRTC] Received data from callee:',
					Buffer.from(data).toString()
				);
			});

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
		[createPeer, socket, outgoingCall, getMediaStream]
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

			newPeer.on('data', (data) => {
				console.log(
					'[WebRTC] Received data from caller:',
					Buffer.from(data).toString()
				);
			});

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
		[createPeer, socket, incomingCall, getMediaStream]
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
