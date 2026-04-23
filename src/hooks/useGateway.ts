'use client';

import { useSocketContext } from '@/components/context/SocketContext';
import { useEffect } from 'react';
import {
	DispatchPayload,
	GatewayEvent,
	GatewayOpcode,
	ServerToClientPayload,
} from '../websocket/protocol';

type DispatchHandler<E extends GatewayEvent> = (
	data: Extract<DispatchPayload, { t: E }>['d']
) => void;

/**
 * Subscribe to a typed gateway DISPATCH event.
 *
 * The subscription is automatically cleaned up when the component unmounts
 * or when any dependency in `deps` changes.
 *
 * @example
 * useGatewayEvent(GatewayEvent.MESSAGE_CREATE, (data) => {
 *   console.log('new message', data.id);
 * });
 */
export function useGatewayEvent<E extends GatewayEvent>(
	event: E,
	handler: DispatchHandler<E>,
	deps: React.DependencyList = []
): void {
	const { socket } = useSocketContext();

	useEffect(() => {
		if (!socket) return;

		const listener = (payload: ServerToClientPayload) => {
			if (payload.op === GatewayOpcode.DISPATCH && payload.t === event) {
				// The narrowed payload is guaranteed to match the event type E,
				// but TypeScript can't prove it through the generic constraint here.
				// eslint-disable-next-line @typescript-eslint/no-explicit-any
				handler((payload as any).d);
			}
		};

		socket.on('gateway', listener);
		return () => {
			socket.off('gateway', listener);
		};
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [socket, event, ...deps]);
}

/**
 * Subscribe to raw gateway payloads (all opcodes).
 * Prefer `useGatewayEvent` unless you need access to non-dispatch payloads.
 */
export function useGatewayRaw(
	handler: (payload: ServerToClientPayload) => void,
	deps: React.DependencyList = []
): void {
	const { socket } = useSocketContext();

	useEffect(() => {
		if (!socket) return;
		socket.on('gateway', handler);
		return () => {
			socket.off('gateway', handler);
		};
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [socket, ...deps]);
}
