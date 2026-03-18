'use client';

import { EndCallSVG } from '@/components/svg/EndCallSVG';
import type { CallPeer } from '@/hooks/useCall';
import { useEffect, useState } from 'react';
import { AvatarFrame } from '../../display/AvatarFrame';

interface IncomingCallModalProps {
	caller: CallPeer;
	onAccept: () => void;
	onDecline: () => void;
	onStopCalling: () => void;
}

export function IncomingCallModal({
	caller,
	onAccept,
	onDecline,
	onStopCalling,
}: IncomingCallModalProps) {
	const [showStopOption, setShowStopOption] = useState(false);
	const fullName = `${caller.firstName} ${caller.lastName}`.trim();

	// Pulsing ring animation
	const [pulse, setPulse] = useState(false);
	useEffect(() => {
		const timer = setInterval(() => setPulse((v) => !v), 1500);
		return () => clearInterval(timer);
	}, []);

	return (
		<div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
			<div className="bg-white rounded-2xl shadow-2xl p-6 w-80 flex flex-col items-center gap-4 animate-in fade-in slide-in-from-bottom-4 duration-300">
				{/* Caller Avatar */}
				<div
					className={`transition-transform duration-700 ${pulse ? 'scale-110' : 'scale-100'}`}
				>
					<AvatarFrame
						avatarUrl={caller.avatar}
						frameWidth={20}
						username={caller.firstName}
					/>
				</div>

				<div className="text-center">
					<p className="font-bold text-gray-900 text-lg">{fullName}</p>
					<p className="text-gray-500 text-sm mt-0.5">Incoming video call...</p>
				</div>

				{/* Accept / Decline */}
				<div className="flex items-center gap-4 mt-2">
					<button
						onClick={onDecline}
						className="flex flex-col items-center gap-1"
					>
						<div className="p-3.5 rounded-full bg-red-500 text-white hover:bg-red-600 transition">
							<EndCallSVG className="h-6 w-6" />
						</div>
						<span className="text-xs text-gray-500">Decline</span>
					</button>

					<button
						onClick={onAccept}
						className="flex flex-col items-center gap-1"
					>
						<div className="p-3.5 rounded-full bg-green-500 text-white hover:bg-green-600 transition">
							<svg
								xmlns="http://www.w3.org/2000/svg"
								className="h-6 w-6"
								fill="none"
								viewBox="0 0 24 24"
								stroke="currentColor"
							>
								<path
									strokeLinecap="round"
									strokeLinejoin="round"
									strokeWidth={2}
									d="M3 5a2 2 0 012-2h3.28a1 1 0 01.948.684l1.498 4.493a1 1 0 01-.502 1.21l-2.257 1.13a11.042 11.042 0 005.516 5.516l1.13-2.257a1 1 0 011.21-.502l4.493 1.498a1 1 0 01.684.949V19a2 2 0 01-2 2h-1C9.716 21 3 14.284 3 6V5z"
								/>
							</svg>
						</div>
						<span className="text-xs text-gray-500">Accept</span>
					</button>
				</div>

				{/* Stop calling for 5 minutes */}
				{!showStopOption ? (
					<button
						onClick={() => setShowStopOption(true)}
						className="text-xs text-gray-400 hover:text-gray-600 mt-1 transition"
					>
						More options...
					</button>
				) : (
					<button
						onClick={onStopCalling}
						className="text-xs bg-orange-100 text-orange-700 px-4 py-1.5 rounded-full hover:bg-orange-200 transition mt-1"
					>
						Stop calling for 5 minutes
					</button>
				)}
			</div>
		</div>
	);
}
