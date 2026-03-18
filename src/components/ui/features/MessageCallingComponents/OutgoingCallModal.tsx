'use client';

import { EndCallSVG } from '@/components/svg/EndCallSVG';
import type { CallPeer } from '@/hooks/useCall';
import { useEffect, useState } from 'react';
import { AvatarFrame } from '../../display/AvatarFrame';

interface OutgoingCallModalProps {
	receiver: CallPeer;
	onCancel: () => void;
}

export function OutgoingCallModal({
	receiver,
	onCancel,
}: OutgoingCallModalProps) {
	const fullName = `${receiver.firstName} ${receiver.lastName}`.trim();
	const [dots, setDots] = useState('');

	useEffect(() => {
		const timer = setInterval(() => {
			setDots((prev) => (prev.length >= 3 ? '' : prev + '.'));
		}, 600);
		return () => clearInterval(timer);
	}, []);

	return (
		<div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
			<div className="bg-white rounded-2xl shadow-2xl p-6 w-80 flex flex-col items-center gap-4">
				<AvatarFrame
					avatarUrl={receiver.avatar}
					frameWidth={20}
					username={receiver.firstName}
				/>

				<div className="text-center">
					<p className="font-bold text-gray-900 text-lg">{fullName || 'Calling'}</p>
					<p className="text-gray-500 text-sm mt-0.5">
						Calling{dots}
					</p>
				</div>

				<button
					onClick={onCancel}
					className="flex flex-col items-center gap-1 mt-2"
				>
					<div className="p-3.5 rounded-full bg-red-500 text-white hover:bg-red-600 transition">
						<EndCallSVG className="h-6 w-6" />
					</div>
					<span className="text-xs text-gray-500">Cancel</span>
				</button>
			</div>
		</div>
	);
}
