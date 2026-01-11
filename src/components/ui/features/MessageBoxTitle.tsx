'use client';

import { BackSVG } from '@/components/svg/BackSVG';
import { InfoSVG } from '@/components/svg/InfoSVG';
import { VideoCallSVG } from '@/components/svg/VideoCallSVG';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import { useFetchUser } from '@/hooks/useFetchUser';
import { ROUTES } from '@/lib/constants';
import Link from 'next/link';
import { useState } from 'react';
import { AvatarFrame } from '../display/AvatarFrame';
import { LoadingAnimation } from '../feedback/LoadingAnimation';

interface MessageBoxTitleProps {
	receiverId: string;
}

export function MessageBoxTitle({ receiverId }: MessageBoxTitleProps) {
	const { user, isLoading } = useFetchUser(receiverId);
	const { isMobile } = useBreakpoint();
	const [showMobileAwaitingToggle, setShowMobileAwaitingToggle] =
		useState(false);

	if (isLoading) {
		return (
			<div className="min-h-screen flex items-center justify-center">
				<LoadingAnimation />
			</div>
		);
	}

	const fullName = `${user.firstName} ${user.lastName}`.trim();

	const handleAccept = () => {
		// TODO: Implement accept friend request
		console.log('Accept friend request');
	};

	const handleDecline = () => {
		// TODO: Implement decline friend request
		console.log('Decline friend request');
	};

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
						{/* {conversation.isOnline && (
									<div className="absolute bottom-0 right-0 w-3.5 h-3.5 bg-green-500 border-2 border-white rounded-full shadow-sm"></div>
								)} */}
					</div>
					<div className="flex flex-col min-w-0">
						<div className="font-bold text-gray-900 text-sm sm:text-lg truncate max-w-50 sm:max-w-75">
							{fullName}
						</div>
						<div className="flex items-center gap-1">
							{/* <span className="text-xs text-gray-500">
							Offline
						</span> */}
							{/* <span className="text-xs text-gray-500">
							{friend.isOnline ? 'Active now' : 'Offline'}
						</span> */}
							{/* {friend.friendshipStatus === 'PENDING' && friend.isSender && (
						<div className="flex items-center gap-2">
							<span className="text-xs bg-yellow-100 text-yellow-700 px-2 py-0.5 rounded-full">
								Request Sent
							</span>
							<button
								onClick={cancelFriendRequest}
								disabled={sendingRequest}
								className="text-xs bg-red-100 text-red-600 px-2 py-0.5 rounded-full hover:bg-red-200 transition disabled:opacity-50"
								title="Cancel friend request"
							>
								Cancel
							</button>
						</div>
					)} */}
							{/* {friend.friendshipStatus === 'PENDING' && friend.isReceiver && ( */}
							{/* <span className="text-xs bg-blue-100 text-blue-700 px-2 py-0.5 rounded-full">
							Pending Request
						</span> */}
							{/* )} */}
							<div className="flex items-center gap-1">
								<button
									onClick={handleAccept}
									className="text-xs bg-green-100 text-green-700 px-3 py-1 rounded-full hover:bg-green-200 transition"
								>
									Accept Friend
								</button>
								<button
									onClick={handleDecline}
									className="text-xs bg-red-100 text-red-600 px-3 py-1 rounded-full hover:bg-red-200 transition"
								>
									Decline
								</button>
							</div>
						</div>
					</div>
				</div>
				<div className="flex flex-row gap-2">
					<button
						onClick={() => {
							// setIsInfoModalOpen(true);
						}}
						className="p-2 sm:p-1.5 rounded-full transition shadow-sm bg-gray-200 text-gray-600 hover:bg-indigo-200"
						title="Video Call"
						disabled={true}
					>
						<VideoCallSVG />
					</button>
					<button
						onClick={() => {
							// setIsInfoModalOpen(true);
						}}
						className="p-2 sm:p-1.5 rounded-full transition shadow-sm bg-gray-200 text-gray-600 hover:bg-indigo-200"
						title="View Profile"
					>
						<InfoSVG />
					</button>
				</div>
			</div>
		</div>
	);
}
