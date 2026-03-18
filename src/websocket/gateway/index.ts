/**
 * Public gateway API.
 *
 * Import domain dispatchers from here rather than from the individual
 * sub-files so you get a stable path regardless of internal reorganisation.
 *
 *   import { dispatchMessageCreate } from '@/websocket/gateway';
 *   import { dispatchFriendRequestCreate } from '@/websocket/gateway';
 */

export * from './messages';
export * from './friendship';
export * from './calling';
