/**
 * Discord-inspired Gateway Protocol
 *
 * Every message over the WebSocket is a GatewayPayload.
 *
 *   { op, t?, d }
 *
 *   op  – opcode, determines the kind of message (see GatewayOpcode)
 *   t   – event name, only present on DISPATCH (op 0) payloads
 *   d   – data, the actual payload body
 *
 * ─── Opcode cheatsheet ────────────────────────────────────────────────────
 *   0   DISPATCH        Server → Client  Real event (t is set)
 *   1   HEARTBEAT       Client → Server  Keep-alive ping
 *   10  HELLO           Server → Client  Sent right after connection
 *   11  HEARTBEAT_ACK   Server → Client  Response to a HEARTBEAT
 * ─────────────────────────────────────────────────────────────────────────
 */

// ---------------------------------------------------------------------------
// Opcodes
// ---------------------------------------------------------------------------

export const GatewayOpcode = {
	/** Server is dispatching a named event to the client. */
	DISPATCH: 0,
	/** Client sends this periodically to keep the connection alive. */
	HEARTBEAT: 1,
	/** Server sends this immediately after a client connects. */
	HELLO: 10,
	/** Server acknowledges a HEARTBEAT from the client. */
	HEARTBEAT_ACK: 11,
	/** Client sends a call action to the server. */
	CALL_ACTION: 31,
} as const;

export type GatewayOpcode = (typeof GatewayOpcode)[keyof typeof GatewayOpcode];

// ---------------------------------------------------------------------------
// Dispatch event names  (t field on op-0 payloads)
// ---------------------------------------------------------------------------

export const GatewayEvent = {
	// ── Messages ──
	/** A new message was sent in a conversation. */
	MESSAGE_CREATE: 'MESSAGE_CREATE',

	// ── Friendship ──
	/** Someone sent the current user a friend request. */
	FRIEND_REQUEST_CREATE: 'FRIEND_REQUEST_CREATE',
	/** The user that received your friend request accepted it. */
	FRIEND_REQUEST_ACCEPT: 'FRIEND_REQUEST_ACCEPT',
	/** The user that received your friend request rejected it. */
	FRIEND_REQUEST_REJECT: 'FRIEND_REQUEST_REJECT',
	/** The user that sent you a friend request cancelled it. */
	FRIEND_REQUEST_CANCEL: 'FRIEND_REQUEST_CANCEL',
	/** A friend removed the current user from their friends list. */
	FRIEND_REMOVE: 'FRIEND_REMOVE',
	/** A user blocked the current user. */
	FRIEND_BLOCK: 'FRIEND_BLOCK',
	/** A user unblocked the current user. */
	FRIEND_UNBLOCK: 'FRIEND_UNBLOCK',

	// ── Video Calling (WebRTC signaling) ──
	/** Incoming call ring — the caller wants to start a video call. */
	CALL_INCOMING: 'CALL_INCOMING',
	/** The receiver accepted the call. */
	CALL_ACCEPTED: 'CALL_ACCEPTED',
	/** The other party declined / cancelled the call. */
	CALL_REJECTED: 'CALL_REJECTED',
	/** The call has ended (either party hung up). */
	CALL_ENDED: 'CALL_ENDED',
	/** WebRTC SDP offer. */
	CALL_OFFER: 'CALL_OFFER',
	/** WebRTC SDP answer. */
	CALL_ANSWER: 'CALL_ANSWER',
	/** WebRTC ICE candidate. */
	CALL_ICE_CANDIDATE: 'CALL_ICE_CANDIDATE',

	// ── Call actions (Client → Server via socket with op 31) ──
	/** Either party ends an active call. */
	CALL_END: 'CALL_END',
	/** Receive Call Offer */
	CALL_RECEIVE_OFFER: 'CALL_RECEIVE_OFFER',
	/** Receive Call Answer */
	CALL_RECEIVE_ANSWER: 'CALL_RECEIVE_ANSWER',
	/** Receive ICE Candidate */
	CALL_RECEIVE_ICE_CANDIDATE: 'CALL_RECEIVE_ICE_CANDIDATE',
} as const;

export type GatewayEvent = (typeof GatewayEvent)[keyof typeof GatewayEvent];

// ---------------------------------------------------------------------------
// Data shapes (d field)
// ---------------------------------------------------------------------------

/** Sent by the server in the HELLO payload. */
export interface HelloData {
	/** How often the client should send HEARTBEAT, in milliseconds. */
	heartbeatInterval: number;
}

// ── Messages ──────────────────────────────────────────────────────────────

export interface MessageCreateData {
	id: string;
	senderId: string;
	receiverId: string;
	content: string;
	type: string;
	createdAt: string;
	metadata: string;
}

// ── Friendship ────────────────────────────────────────────────────────────

export interface FriendRequestCreateData {
	requestId: string;
	sender: {
		userId: string;
		firstName: string;
		lastName: string;
		avatar: string | null;
	};
	createdAt: string;
}

export interface FriendRequestAcceptData {
	requestId: string;
	/** The user who accepted the request. */
	userId: string;
	friend: {
		userId: string;
		firstName: string;
		lastName: string;
		avatar: string | null;
	};
}

export interface FriendRequestRejectData {
	requestId: string;
	/** The user who rejected the request. */
	userId: string;
}

export interface FriendRequestCancelData {
	requestId: string;
	/** The user who cancelled the request. */
	userId: string;
}

export interface FriendRemoveData {
	/** The user who performed the removal. */
	userId: string;
}

export interface FriendBlockData {
	/** The user who performed the block. */
	userId: string;
}

export interface FriendUnblockData {
	/** The user who performed the unblock. */
	userId: string;
}

// ── Video Calling ─────────────────────────────────────────────────────────

export interface CallIncomingData {
	callLogId: string;
	caller: {
		userId: string;
		firstName: string;
		lastName: string;
		avatar: string | null;
	};
}

export interface CallOutgoingData {
	callLogId: string;
	callee: {
		userId: string;
		firstName: string;
		lastName: string;
		avatar: string | null;
	};
}

export interface CallAcceptedData {
	messageId: string;
	callLogId: string;
}

export interface CallRejectedData {
	messageId: string;
	callLogId: string;
	reason: 'declined' | 'missed' | 'cancelled';
}

export interface CallEndedData {
	messageId: string;
	callLogId: string;
	duration: number | null;
}

export interface CallOfferData {
	callLogId: string;
	/** The SDP offer produced by the caller's RTCPeerConnection. */
	sdp: RTCSessionDescriptionInit;
}

export interface CallAnswerData {
	callLogId: string;
	/** The SDP answer produced by the callee's RTCPeerConnection. */
	sdp: RTCSessionDescriptionInit;
}

export interface CallIceCandidateData {
	callLogId: string;
	/** An ICE candidate gathered by either party. */
	candidate: RTCIceCandidateInit;
}

// ── Call action data (client → server) ────────────────────────────────────

export interface CallEndAction {
	callLogId: string;
}

export interface CallReceiveOfferAction {
	callLogId: string;
	/** SDP offer to be forwarded by the server to the remote peer. */
	sdp: RTCSessionDescriptionInit;
}

export interface CallReceiveAnswerAction {
	callLogId: string;
	/** SDP answer to be forwarded by the server to the remote peer. */
	sdp: RTCSessionDescriptionInit;
}

export interface CallReceiveIceCandidateAction {
	callLogId: string;
	/** ICE candidate to be forwarded by the server to the remote peer. */
	candidate: RTCIceCandidateInit;
}

// ---------------------------------------------------------------------------
// Strongly-typed payload union
// ---------------------------------------------------------------------------

/** A payload where the client sends a heartbeat (no data needed). */
export interface HeartbeatPayload {
	op: typeof GatewayOpcode.HEARTBEAT;
	t: null;
	d: null;
}

/** The HELLO payload sent by the server right after connection. */
export interface HelloPayload {
	op: typeof GatewayOpcode.HELLO;
	t: null;
	d: HelloData;
}

/** The HEARTBEAT_ACK payload sent by the server after a HEARTBEAT. */
export interface HeartbeatAckPayload {
	op: typeof GatewayOpcode.HEARTBEAT_ACK;
	t: null;
	d: null;
}

/** A strongly-typed DISPATCH payload for each event. */
export type DispatchPayload =
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.MESSAGE_CREATE;
			d: MessageCreateData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.FRIEND_REQUEST_CREATE;
			d: FriendRequestCreateData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.FRIEND_REQUEST_ACCEPT;
			d: FriendRequestAcceptData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.FRIEND_REQUEST_REJECT;
			d: FriendRequestRejectData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.FRIEND_REQUEST_CANCEL;
			d: FriendRequestCancelData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.FRIEND_REMOVE;
			d: FriendRemoveData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.FRIEND_BLOCK;
			d: FriendBlockData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.FRIEND_UNBLOCK;
			d: FriendUnblockData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.CALL_INCOMING;
			d: CallIncomingData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.CALL_ACCEPTED;
			d: CallAcceptedData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.CALL_REJECTED;
			d: CallRejectedData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.CALL_ENDED;
			d: CallEndedData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.CALL_OFFER;
			d: CallOfferData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.CALL_ANSWER;
			d: CallAnswerData;
	  }
	| {
			op: typeof GatewayOpcode.DISPATCH;
			t: typeof GatewayEvent.CALL_ICE_CANDIDATE;
			d: CallIceCandidateData;
	  };

export type CallActionPayload =
	| {
			op: typeof GatewayOpcode.CALL_ACTION;
			t: typeof GatewayEvent.CALL_END;
			d: CallEndAction;
	  }
	| {
			op: typeof GatewayOpcode.CALL_ACTION;
			t: typeof GatewayEvent.CALL_RECEIVE_OFFER;
			d: CallReceiveOfferAction;
	  }
	| {
			op: typeof GatewayOpcode.CALL_ACTION;
			t: typeof GatewayEvent.CALL_RECEIVE_ANSWER;
			d: CallReceiveAnswerAction;
	  }
	| {
			op: typeof GatewayOpcode.CALL_ACTION;
			t: typeof GatewayEvent.CALL_RECEIVE_ICE_CANDIDATE;
			d: CallReceiveIceCandidateAction;
	  };

/** Any payload sent by the server to clients. */
export type ClientToServerPayload = HeartbeatPayload | CallActionPayload;

/** All possible payloads that the server sends to clients. */
export type ServerToClientPayload =
	| HelloPayload
	| HeartbeatAckPayload
	| DispatchPayload;
