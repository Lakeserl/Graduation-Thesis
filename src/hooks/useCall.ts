'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useSocket } from './useSocket';
import { initiateCall } from '@/lib/api';
import {
	CallAcceptedData,
	CallAnswerData,
	CallEndedData,
	CallIceCandidateData,
	CallIncomingData,
	CallOfferData,
	CallRejectedData,
	GatewayEvent,
	GatewayOpcode,
	ServerPayload,
} from '@/websocket/protocol';

// ─── Types ───────────────────────────────────────────────────────────────────

export type CallStatus =
	| 'idle'
	| 'calling' // Caller is waiting for receiver to pick up
	| 'ringing' // Receiver is being rung
	| 'connecting' // WebRTC negotiation in progress
	| 'connected' // Call is active
	| 'ended';

export interface CallPeer {
	userId: string;
	firstName: string;
	lastName: string;
	avatar: string | null;
}

export interface UseCallReturn {
	// State
	callStatus: CallStatus;
	callLogId: string | null;
	remotePeer: CallPeer | null;
	localStream: MediaStream | null;
	remoteStream: MediaStream | null;

	// Actions
	startCall: (receiverId: string, peerInfo?: CallPeer) => Promise<void>;
	acceptIncoming: () => Promise<void>;
	rejectIncoming: () => void;
	cooldownIncoming: () => void;
	hangUp: () => void;

	// Media toggles
	isVideoEnabled: boolean;
	isAudioEnabled: boolean;
	toggleVideo: () => void;
	toggleAudio: () => void;

	// Device management
	switchCamera: (deviceId: string) => Promise<void>;
	switchMicrophone: (deviceId: string) => Promise<void>;
}

// ─── ICE servers (STUN + optional TURN) ─────────────────────────────────────

const ICE_SERVERS: RTCIceServer[] = [
	{ urls: 'stun:stun.l.google.com:19302' },
	{ urls: 'stun:stun1.l.google.com:19302' },
	{ urls: 'stun:stun2.l.google.com:19302' },
];

// ─── Hook ────────────────────────────────────────────────────────────────────

export function useCall(currentUserId: string | null): UseCallReturn {
	const socket = useSocket();

	// ── State ───────────────────────────────────────────────────────────
	const [callStatus, setCallStatus] = useState<CallStatus>('idle');
	const [callLogId, setCallLogId] = useState<string | null>(null);
	const [remotePeer, setRemotePeer] = useState<CallPeer | null>(null);
	const [localStream, setLocalStream] = useState<MediaStream | null>(null);
	const [remoteStream, setRemoteStream] = useState<MediaStream | null>(null);
	const [isVideoEnabled, setIsVideoEnabled] = useState(true);
	const [isAudioEnabled, setIsAudioEnabled] = useState(true);

	// ── Refs ────────────────────────────────────────────────────────────
	const pcRef = useRef<RTCPeerConnection | null>(null);
	const callLogIdRef = useRef<string | null>(null);
	const remotePeerRef = useRef<CallPeer | null>(null);
	const localStreamRef = useRef<MediaStream | null>(null);
	const pendingCandidatesRef = useRef<RTCIceCandidateInit[]>([]);

	// Keep refs in sync
	useEffect(() => {
		callLogIdRef.current = callLogId;
	}, [callLogId]);
	useEffect(() => {
		remotePeerRef.current = remotePeer;
	}, [remotePeer]);
	useEffect(() => {
		localStreamRef.current = localStream;
	}, [localStream]);

	// ── Helpers ─────────────────────────────────────────────────────────

	const cleanup = useCallback(() => {
		pcRef.current?.close();
		pcRef.current = null;
		localStreamRef.current?.getTracks().forEach((t) => t.stop());
		setLocalStream(null);
		setRemoteStream(null);
		setCallLogId(null);
		setRemotePeer(null);
		setCallStatus('idle');
		setIsVideoEnabled(true);
		setIsAudioEnabled(true);
		pendingCandidatesRef.current = [];
	}, []);

	const getLocalMedia = useCallback(
		async (videoDeviceId?: string, audioDeviceId?: string) => {
			const constraints: MediaStreamConstraints = {
				video: videoDeviceId ? { deviceId: { exact: videoDeviceId } } : true,
				audio: audioDeviceId ? { deviceId: { exact: audioDeviceId } } : true,
			};
			const stream = await navigator.mediaDevices.getUserMedia(constraints);
			setLocalStream(stream);
			localStreamRef.current = stream;
			return stream;
		},
		[]
	);

	const createPeerConnection = useCallback(
		(logId: string) => {
			const pc = new RTCPeerConnection({ iceServers: ICE_SERVERS });

			pc.onicecandidate = (e) => {
				if (e.candidate && socket && currentUserId) {
					socket.emit('gateway', {
						op: GatewayOpcode.DISPATCH,
						t: GatewayEvent.CALL_ICE_CANDIDATE,
						d: {
							callLogId: logId,
							candidate: e.candidate.toJSON(),
							fromUserId: currentUserId,
						},
					});
				}
			};

			pc.ontrack = (e) => {
				setRemoteStream(e.streams[0] ?? null);
			};

			pc.onconnectionstatechange = () => {
				if (
					pc.connectionState === 'disconnected' ||
					pc.connectionState === 'failed'
				) {
					cleanup();
				}
			};

			pcRef.current = pc;
			return pc;
		},
		[socket, currentUserId, cleanup]
	);

	const processPendingCandidates = useCallback(async () => {
		const pc = pcRef.current;
		if (!pc || !pc.remoteDescription) return;
		for (const candidate of pendingCandidatesRef.current) {
			await pc.addIceCandidate(new RTCIceCandidate(candidate));
		}
		pendingCandidatesRef.current = [];
	}, []);

	// ── Actions ─────────────────────────────────────────────────────────

	const startCall = useCallback(
		async (receiverId: string, peerInfo?: CallPeer) => {
			if (callStatus !== 'idle') return;
			setCallStatus('calling');

			try {
				const res = await initiateCall(receiverId);
				const data = await res.json();
				if (!res.ok) {
					setCallStatus('idle');
					throw new Error(data.message || 'Failed to initiate call');
				}

				const logId = data.data.callLogId as string;
				setCallLogId(logId);
				callLogIdRef.current = logId;
				setRemotePeer(
					peerInfo ?? {
						userId: receiverId,
						firstName: '',
						lastName: '',
						avatar: null,
					}
				);
			} catch (err) {
				console.error('[useCall] startCall error:', err);
				setCallStatus('idle');
				throw err;
			}
		},
		[callStatus]
	);

	const acceptIncoming = useCallback(async () => {
		const logId = callLogIdRef.current;
		const peer = remotePeerRef.current;
		if (!logId || !peer || !socket) return;

		setCallStatus('connecting');

		try {
			// Tell server via WebSocket
			socket.emit('gateway', {
				op: GatewayOpcode.DISPATCH,
				t: GatewayEvent.CALL_ACCEPT,
				d: { callLogId: logId },
			});

			// Get local media and set up peer connection
			const stream = await getLocalMedia();
			const pc = createPeerConnection(logId);
			stream.getTracks().forEach((track) => pc.addTrack(track, stream));

			// The caller will send the offer; we wait for it
		} catch (err) {
			console.error('[useCall] acceptIncoming error:', err);
			cleanup();
		}
	}, [cleanup, getLocalMedia, createPeerConnection, socket]);

	const rejectIncoming = useCallback(() => {
		const logId = callLogIdRef.current;
		if (!logId || !socket) return;

		socket.emit('gateway', {
			op: GatewayOpcode.DISPATCH,
			t: GatewayEvent.CALL_REJECT,
			d: { callLogId: logId },
		});
		cleanup();
	}, [cleanup, socket]);

	const cooldownIncoming = useCallback(() => {
		const logId = callLogIdRef.current;
		if (!logId || !socket) return;

		socket.emit('gateway', {
			op: GatewayOpcode.DISPATCH,
			t: GatewayEvent.CALL_COOLDOWN,
			d: { callLogId: logId },
		});
		cleanup();
	}, [cleanup, socket]);

	const hangUp = useCallback(() => {
		const logId = callLogIdRef.current;
		if (!logId || !socket) return;

		socket.emit('gateway', {
			op: GatewayOpcode.DISPATCH,
			t: GatewayEvent.CALL_END,
			d: { callLogId: logId },
		});
		cleanup();
	}, [cleanup, socket]);

	// ── Media toggles ───────────────────────────────────────────────────

	const toggleVideo = useCallback(() => {
		localStreamRef.current?.getVideoTracks().forEach((t) => {
			t.enabled = !t.enabled;
			setIsVideoEnabled(t.enabled);
		});
	}, []);

	const toggleAudio = useCallback(() => {
		localStreamRef.current?.getAudioTracks().forEach((t) => {
			t.enabled = !t.enabled;
			setIsAudioEnabled(t.enabled);
		});
	}, []);

	// ── Device switching ────────────────────────────────────────────────

	const replaceTrack = useCallback(
		async (kind: 'video' | 'audio', deviceId: string) => {
			const pc = pcRef.current;
			const stream = localStreamRef.current;
			if (!pc || !stream) return;

			const constraints =
				kind === 'video'
					? { video: { deviceId: { exact: deviceId } } }
					: { audio: { deviceId: { exact: deviceId } } };
			const newStream = await navigator.mediaDevices.getUserMedia(constraints);
			const newTrack = newStream.getTracks()[0];

			// Replace in peer connection
			const sender = pc.getSenders().find((s) => s.track?.kind === kind);
			if (sender) await sender.replaceTrack(newTrack);

			// Replace in local stream
			const oldTrack =
				kind === 'video'
					? stream.getVideoTracks()[0]
					: stream.getAudioTracks()[0];
			if (oldTrack) {
				stream.removeTrack(oldTrack);
				oldTrack.stop();
			}
			stream.addTrack(newTrack);
			setLocalStream(new MediaStream(stream.getTracks()));
		},
		[]
	);

	const switchCamera = useCallback(
		(deviceId: string) => replaceTrack('video', deviceId),
		[replaceTrack]
	);

	const switchMicrophone = useCallback(
		(deviceId: string) => replaceTrack('audio', deviceId),
		[replaceTrack]
	);

	// ── Gateway event handlers (single listener to avoid multiple useSocket) ──

	// Refs to keep handler closures up-to-date without re-registering the listener
	const callStatusRef = useRef(callStatus);
	callStatusRef.current = callStatus;

	const getLocalMediaRef = useRef(getLocalMedia);
	getLocalMediaRef.current = getLocalMedia;

	const createPeerConnectionRef = useRef(createPeerConnection);
	createPeerConnectionRef.current = createPeerConnection;

	const processPendingCandidatesRef2 = useRef(processPendingCandidates);
	processPendingCandidatesRef2.current = processPendingCandidates;

	const cleanupRef = useRef(cleanup);
	cleanupRef.current = cleanup;

	useEffect(() => {
		if (!socket) return;

		const listener = async (payload: ServerPayload) => {
			if (payload.op !== GatewayOpcode.DISPATCH) return;

			switch (payload.t) {
				// CALL_INCOMING — someone is calling us
				case GatewayEvent.CALL_INCOMING: {
					const data = payload.d as CallIncomingData;
					if (callStatusRef.current !== 'idle') return;
					setCallLogId(data.callLogId);
					callLogIdRef.current = data.callLogId;
					setRemotePeer(data.caller);
					remotePeerRef.current = data.caller;
					setCallStatus('ringing');
					break;
				}

				// CALL_ACCEPTED — receiver picked up (we are the caller)
				case GatewayEvent.CALL_ACCEPTED: {
					const data = payload.d as CallAcceptedData;
					if (callLogIdRef.current !== data.callLogId) return;
					setCallStatus('connecting');

					try {
						const stream = await getLocalMediaRef.current();
						const pc = createPeerConnectionRef.current(data.callLogId);
						stream
							.getTracks()
							.forEach((track) => pc.addTrack(track, stream));

						const offer = await pc.createOffer();
						await pc.setLocalDescription(offer);

						socket.emit('gateway', {
							op: GatewayOpcode.DISPATCH,
							t: GatewayEvent.CALL_OFFER,
							d: {
								callLogId: data.callLogId,
								sdp: offer,
								fromUserId: currentUserId!,
							},
						});
					} catch (err) {
						console.error(
							'[useCall] CALL_ACCEPTED handler error:',
							err
						);
						cleanupRef.current();
					}
					break;
				}

				// CALL_OFFER — receive WebRTC offer (we are the receiver)
				case GatewayEvent.CALL_OFFER: {
					const data = payload.d as CallOfferData;
					if (callLogIdRef.current !== data.callLogId) return;
					const pc = pcRef.current;
					if (!pc) return;

					try {
						await pc.setRemoteDescription(
							new RTCSessionDescription(data.sdp)
						);
						await processPendingCandidatesRef2.current();

						const answer = await pc.createAnswer();
						await pc.setLocalDescription(answer);

						socket.emit('gateway', {
							op: GatewayOpcode.DISPATCH,
							t: GatewayEvent.CALL_ANSWER,
							d: {
								callLogId: data.callLogId,
								sdp: answer,
								fromUserId: currentUserId!,
							},
						});

						setCallStatus('connected');
					} catch (err) {
						console.error(
							'[useCall] CALL_OFFER handler error:',
							err
						);
					}
					break;
				}

				// CALL_ANSWER — receive WebRTC answer (we are the caller)
				case GatewayEvent.CALL_ANSWER: {
					const data = payload.d as CallAnswerData;
					if (callLogIdRef.current !== data.callLogId) return;
					const pc = pcRef.current;
					if (!pc) return;

					try {
						await pc.setRemoteDescription(
							new RTCSessionDescription(data.sdp)
						);
						await processPendingCandidatesRef2.current();
						setCallStatus('connected');
					} catch (err) {
						console.error(
							'[useCall] CALL_ANSWER handler error:',
							err
						);
					}
					break;
				}

				// CALL_ICE_CANDIDATE — receive ICE candidate
				case GatewayEvent.CALL_ICE_CANDIDATE: {
					const data = payload.d as CallIceCandidateData;
					if (callLogIdRef.current !== data.callLogId) return;
					const pc = pcRef.current;

					if (!pc || !pc.remoteDescription) {
						pendingCandidatesRef.current.push(data.candidate);
						return;
					}

					try {
						await pc.addIceCandidate(
							new RTCIceCandidate(data.candidate)
						);
					} catch (err) {
						console.error('[useCall] ICE candidate error:', err);
					}
					break;
				}

				// CALL_REJECTED — the other party declined or cancelled
				case GatewayEvent.CALL_REJECTED: {
					const data = payload.d as CallRejectedData;
					if (callLogIdRef.current !== data.callLogId) return;
					cleanupRef.current();
					break;
				}

				// CALL_ENDED — the other party hung up
				case GatewayEvent.CALL_ENDED: {
					const data = payload.d as CallEndedData;
					if (callLogIdRef.current !== data.callLogId) return;
					cleanupRef.current();
					break;
				}
			}
		};

		socket.on('gateway', listener);
		return () => {
			socket.off('gateway', listener);
		};
	}, [socket, currentUserId]);

	// ── Cleanup on unmount ──────────────────────────────────────────────
	useEffect(() => {
		return () => {
			pcRef.current?.close();
			localStreamRef.current?.getTracks().forEach((t) => t.stop());
		};
	}, []);

	return {
		callStatus,
		callLogId,
		remotePeer,
		localStream,
		remoteStream,
		startCall,
		acceptIncoming,
		rejectIncoming,
		cooldownIncoming,
		hangUp,
		isVideoEnabled,
		isAudioEnabled,
		toggleVideo,
		toggleAudio,
		switchCamera,
		switchMicrophone,
	};
}
