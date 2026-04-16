'use client';

import Constants from '@/lib/constants/Contants';
import { CallMetadata, messageMetadataResolvable } from '@/lib/utilities';
import { Message } from '@/redux/messages/MessagesSlice';
import { useEffect, useState } from 'react';

interface MessageBoxChatCallProps {
	raw: Message;
	type: 'SELF' | 'OPPOSITE';
}

type StatusConfig = {
	label: string;
	boxClass: string;
	textClass: string;
	icon: string;
};

type EffectiveStatus = CallMetadata['status'] | 'RINGING';

const STATUS_CONFIG: Record<EffectiveStatus, StatusConfig> = {
	MISSED: {
		label: 'Nhỡ cuộc gọi',
		boxClass: 'bg-red-50 border-red-200',
		textClass: 'text-red-600',
		icon: '📵',
	},
	RINGING: {
		label: 'Đang đổ chuông',
		boxClass: 'bg-blue-50 border-blue-200',
		textClass: 'text-blue-600',
		icon: '🔔',
	},
	CANCELLED: {
		label: 'Đã hủy',
		boxClass: 'bg-gray-100 border-gray-300',
		textClass: 'text-gray-500',
		icon: '✖',
	},
	DECLINED: {
		label: 'Đã từ chối',
		boxClass: 'bg-orange-50 border-orange-200',
		textClass: 'text-orange-600',
		icon: '🚫',
	},
	ANSWERED: {
		label: 'Đang hoạt động',
		boxClass: 'bg-green-50 border-green-200',
		textClass: 'text-green-600',
		icon: '🟢',
	},
	COMPLETED: {
		label: 'Đã hoàn thành',
		boxClass: 'bg-green-50 border-green-200',
		textClass: 'text-green-700',
		icon: '✓',
	},
	FAILED: {
		label: 'Thất bại',
		boxClass: 'bg-red-50 border-red-200',
		textClass: 'text-red-600',
		icon: '⚠',
	},
};

function formatDuration(totalSeconds: number): string {
	const h = Math.floor(totalSeconds / 3600);
	const m = Math.floor((totalSeconds % 3600) / 60);
	const s = totalSeconds % 60;
	const parts: string[] = [];
	if (h > 0) parts.push(`${h}h`);
	if (m > 0 || h > 0) parts.push(`${m}m`);
	parts.push(`${String(s).padStart(2, '0')}s`);
	return parts.join(' ');
}

export function MessageBoxChatCall({ raw, type }: MessageBoxChatCallProps) {
	const metadata = messageMetadataResolvable<CallMetadata>(raw);
	const [elapsed, setElapsed] = useState('');
	const [mountedAt] = useState(() => Date.now());

	const rawStatus = metadata?.status ?? 'MISSED';
	const effectiveStatus: EffectiveStatus =
		rawStatus === 'MISSED' &&
		metadata?.startedAt &&
		mountedAt - new Date(metadata.startedAt).getTime() <
			Constants.CALL_RINGING_TIMEOUT_MS
			? 'RINGING'
			: rawStatus;
	const status = effectiveStatus;
	const config = STATUS_CONFIG[status];

	useEffect(() => {
		if (status !== 'ANSWERED' || !metadata?.startedAt) return;

		const startedAt = new Date(metadata.startedAt).getTime();
		const tick = () => {
			const seconds = Math.max(0, Math.floor((Date.now() - startedAt) / 1000));
			setElapsed(formatDuration(seconds));
		};
		tick();
		const id = setInterval(tick, 1000);
		return () => clearInterval(id);
	}, [status, metadata?.startedAt]);

	let durationLine: string | null = null;
	if (status === 'ANSWERED') {
		durationLine = elapsed;
	} else if (
		status === 'COMPLETED' &&
		metadata?.startedAt &&
		metadata?.endedAt
	) {
		const seconds = Math.max(
			0,
			Math.floor(
				(new Date(metadata.endedAt).getTime() -
					new Date(metadata.startedAt).getTime()) /
					1000
			)
		);
		durationLine = `Đã gọi trong ${formatDuration(seconds)}`;
	}

	const align = type === 'SELF' ? 'justify-end' : 'justify-start';

	return (
		<div className={`flex ${align}`}>
			<div
				className={`rounded-2xl border px-4 py-3 min-w-45 max-w-60 ${config.boxClass}`}
			>
				{/* Header */}
				<div className="flex items-center gap-2 mb-2">
					<span className="text-xl leading-none">📹</span>
					<span className="font-semibold text-gray-800 text-sm">
						Cuộc gọi video
					</span>
				</div>

				{/* Status */}
				<div
					className={`flex items-center gap-1.5 text-sm font-medium ${config.textClass}`}
				>
					<span className="text-base leading-none">{config.icon}</span>
					<span>{config.label}</span>
				</div>

				{/* Duration / Live Timer */}
				{durationLine && (
					<p
						className={`text-xs font-mono mt-1.5 tabular-nums ${config.textClass}`}
					>
						{durationLine}
					</p>
				)}
			</div>
		</div>
	);
}
