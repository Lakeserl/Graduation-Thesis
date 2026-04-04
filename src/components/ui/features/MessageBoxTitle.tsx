'use client';

import { useSocketContext } from '@/components/context/SocketContext';
import { BackSVG } from '@/components/svg/BackSVG';
import { InfoSVG } from '@/components/svg/InfoSVG';
import { VideoCallSVG } from '@/components/svg/VideoCallSVG';
import { Modal } from '@/components/ui/atoms/Modal';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import { useFetchUser } from '@/hooks/useFetchUser';
import {
	acceptFriendRequest,
	rejectFriendRequest,
	requestVideoCall,
} from '@/lib/api';
import { ROUTES } from '@/lib/constants';
import { fullNameParser } from '@/lib/utilities';
import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AvatarFrame } from '../display/AvatarFrame';
import { toast } from '../display/Toast';
import { LoadingAnimation } from '../feedback/LoadingAnimation';
import { MessageUserInfo } from './MessageUserInfo';

interface MessageBoxTitleProps {
	receiverId: string;
}

export function MessageBoxTitle({ receiverId }: MessageBoxTitleProps) {
	const { user, isLoading } = useFetchUser(receiverId);
	const { socket, setOutgoingCall } = useSocketContext();
	const { isMobile } = useBreakpoint();
	const [showMobileAwaitingToggle, setShowMobileAwaitingToggle] =
		useState(false);
	const [isSending, setIsSending] = useState(false);
	const [isVideoCallRequest, setIsVideoCallRequest] = useState(false);
	const [isInfoOpen, setIsInfoOpen] = useState(false);
	const toggleRef = useRef<HTMLDivElement>(null);

	const dispatch = useAppDispatch();
	const { requests, sent, friends } = useAppSelector((state) => state.friends);

	const requestId = requests[receiverId];
	const isFriend = !!friends[receiverId];
	const hasPendingRequest = !!requestId;
	const hasSentRequest = !!sent[receiverId];

	const handleVideoCallClick = useCallback(async () => {
		try {
			setIsVideoCallRequest(true);

			if (!isFriend) return toast.error('You can only call your friends!');
			if (!socket?.id)
				return toast.error('Socket not connected. Please try again later.');

			setIsVideoCallRequest(true);

			const res = await requestVideoCall(receiverId, socket.id);
			const data = await res.json();
			if (!res.ok || !data.success) {
				throw new Error(data.message || 'Failed to request video call');
			}

			const callLogId = data.data.callLogId;
			setOutgoingCall({
				callLogId,
				callee: {
					userId: receiverId,
					firstName: user.firstName,
					lastName: user.lastName,
					avatar: user.avatar,
				},
			});
		} catch (error) {
			console.error(error);
			toast.error((error as Error)?.message);
		} finally {
			setIsVideoCallRequest(false);
		}
	}, [isFriend, socket, receiverId, user, setOutgoingCall]);

	useEffect(() => {
		if (!showMobileAwaitingToggle) return;
		const handleClickOutside = (e: MouseEvent) => {
			if (toggleRef.current && !toggleRef.current.contains(e.target as Node)) {
				setShowMobileAwaitingToggle(false);
			}
		};
		document.addEventListener('mousedown', handleClickOutside);
		return () => document.removeEventListener('mousedown', handleClickOutside);
	}, [showMobileAwaitingToggle]);

	if (isLoading) {
		return (
			<div className="min-h-screen flex items-center justify-center">
				<LoadingAnimation />
			</div>
		);
	}

	const fullName = fullNameParser(user.firstName, user.lastName);

	const handleAccept = async () => {
		if (isSending || !requestId) return;
		setIsSending(true);
		try {
			const res = await acceptFriendRequest(requestId);
			if (res.ok) {
				dispatch(friendsActions.removeRequest({ userId: receiverId }));
				dispatch(friendsActions.addFriends([receiverId]));
			}
		} catch (err) {
			console.error('Failed to accept friend request:', err);
		} finally {
			setIsSending(false);
			setShowMobileAwaitingToggle(false);
		}
	};

	const handleDecline = async () => {
		if (isSending || !requestId) return;
		setIsSending(true);
		try {
			const res = await rejectFriendRequest(requestId);
			if (res.ok) {
				dispatch(friendsActions.removeRequest({ userId: receiverId }));
			}
		} catch (err) {
			console.error('Failed to decline friend request:', err);
		} finally {
			setIsSending(false);
			setShowMobileAwaitingToggle(false);
		}
	};

	// Status row rendered below the username
	let statusContent: React.ReactNode = null;

	if (isFriend) {
		statusContent = <span className="text-xs text-gray-500">Offline</span>;
	} else if (hasSentRequest) {
		statusContent = (
			<span className="text-xs bg-yellow-100 text-yellow-700 px-2 py-0.5 rounded-full">
				Request Pending
			</span>
		);
	} else if (hasPendingRequest) {
		if (isMobile) {
			statusContent = (
				<div ref={toggleRef} className="relative flex items-center">
					<button
						onClick={() => setShowMobileAwaitingToggle((v) => !v)}
						disabled={isSending}
						className="text-xs bg-blue-100 text-blue-700 px-3 py-1 rounded-full hover:bg-blue-200 transition disabled:opacity-50"
					>
						Respond to Request
					</button>
					{showMobileAwaitingToggle && (
						<div className="absolute top-full left-0 mt-1.5 z-20 flex flex-col gap-1 bg-white border border-gray-200 rounded-xl shadow-lg p-2 min-w-32.5">
							<button
								onClick={handleAccept}
								disabled={isSending}
								className="text-xs bg-green-100 text-green-700 px-3 py-1.5 rounded-lg hover:bg-green-200 transition disabled:opacity-50 text-left"
							>
								Accept
							</button>
							<button
								onClick={handleDecline}
								disabled={isSending}
								className="text-xs bg-red-100 text-red-600 px-3 py-1.5 rounded-lg hover:bg-red-200 transition disabled:opacity-50 text-left"
							>
								Decline
							</button>
						</div>
					)}
				</div>
			);
		} else {
			statusContent = (
				<div className="flex items-center gap-1">
					<button
						onClick={handleAccept}
						disabled={isSending}
						className="text-xs bg-green-100 text-green-700 px-3 py-1 rounded-full hover:bg-green-200 transition disabled:opacity-50"
					>
						Accept Friend
					</button>
					<button
						onClick={handleDecline}
						disabled={isSending}
						className="text-xs bg-red-100 text-red-600 px-3 py-1 rounded-full hover:bg-red-200 transition disabled:opacity-50"
					>
						Decline
					</button>
				</div>
			);
		}
	}

	return (
		<div className="backdrop-blur-md shrink-0 z-10">
			<div className="flex items-center justify-between">
				<Link href={ROUTES.HOME} className="p-2 py-3 lg:hidden">
					<BackSVG />
				</Link>
				<div className="flex items-center gap-3 flex-1">
					<div className="relative">
						<AvatarFrame
							avatarUrl={user.avatar}
							frameWidth={10}
							username={user.firstName}
						/>
					</div>
					<div className="flex flex-col min-w-0">
						<div className="font-bold text-gray-900 text-sm sm:text-lg truncate max-w-50 sm:max-w-75">
							{fullName}
						</div>
						<div className="flex items-center gap-1">{statusContent}</div>
					</div>
				</div>
				<div className="flex flex-row gap-2">
					<button
						className="p-2 sm:p-1.5 rounded-full transition shadow-sm bg-gray-200 text-gray-600 hover:bg-indigo-200"
						title="Video Call"
						disabled={!isFriend || isVideoCallRequest}
						onClick={handleVideoCallClick}
					>
						<VideoCallSVG />
					</button>
					<button
						onClick={() => setIsInfoOpen(true)}
						className="p-2 sm:p-1.5 rounded-full transition shadow-sm bg-gray-200 text-gray-600 hover:bg-indigo-200"
						title="View Profile"
					>
						<InfoSVG />
					</button>
				</div>
			</div>

			{/* User info modal */}
			<Modal
				isOpen={isInfoOpen}
				onClose={() => setIsInfoOpen(false)}
				showCloseButton
				className="w-full max-w-xs sm:max-w-sm mx-4"
			>
				<MessageUserInfo
					userId={receiverId}
					onClose={() => setIsInfoOpen(false)}
				/>
			</Modal>
		</div>
	);
}
