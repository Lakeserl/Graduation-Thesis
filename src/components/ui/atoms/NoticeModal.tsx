'use client';

import { Modal } from './Modal';

export interface NoticeModalProps {
	isOpen: boolean;
	onClose: () => void;
	title: string;
	description?: string;
	/** Text for the dismiss button. Default: "OK" */
	okText?: string;
	/** Visual style of the notice. Default: "info" */
	variant?: 'info' | 'success' | 'warning' | 'error';
	/** Override the modal stack order. Defaults to Modal's built-in default. */
	zIndex?: number;
}

const variantStyles: Record<
	NonNullable<NoticeModalProps['variant']>,
	{ icon: string; iconClass: string; buttonClass: string }
> = {
	info: {
		icon: 'ℹ',
		iconClass: 'bg-indigo-100 text-indigo-600',
		buttonClass: 'bg-indigo-500 hover:bg-indigo-600 text-white',
	},
	success: {
		icon: '✓',
		iconClass: 'bg-green-100 text-green-600',
		buttonClass: 'bg-green-500 hover:bg-green-600 text-white',
	},
	warning: {
		icon: '⚠',
		iconClass: 'bg-yellow-100 text-yellow-600',
		buttonClass: 'bg-yellow-500 hover:bg-yellow-600 text-white',
	},
	error: {
		icon: '✕',
		iconClass: 'bg-red-100 text-red-600',
		buttonClass: 'bg-red-500 hover:bg-red-600 text-white',
	},
};

export function NoticeModal({
	isOpen,
	onClose,
	title,
	description,
	okText = 'OK',
	variant = 'info',
	zIndex,
}: NoticeModalProps) {
	const { icon, iconClass, buttonClass } = variantStyles[variant];

	return (
		<Modal
			isOpen={isOpen}
			onClose={onClose}
			closeOnOutsideClick
			closeOnEsc
			className="p-6 w-full max-w-sm mx-4"
			zIndex={zIndex}
		>
			<div className="flex items-start gap-3 mb-4">
				<span
					className={`shrink-0 w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold ${iconClass}`}
				>
					{icon}
				</span>
				<h2 className="text-base font-semibold text-gray-900 mt-1">{title}</h2>
			</div>
			{description && (
				<p className="text-sm text-gray-500 mb-5 pl-11">{description}</p>
			)}
			<div className="flex justify-end mt-5">
				<button
					onClick={onClose}
					className={`px-4 py-1.5 text-sm rounded-lg transition ${buttonClass}`}
				>
					{okText}
				</button>
			</div>
		</Modal>
	);
}
