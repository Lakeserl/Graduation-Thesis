'use client';

import { Modal } from './Modal';

export interface ConfirmationModalProps {
	isOpen: boolean;
	onClose: () => void;
	title: string;
	description?: string;
	/** Text for the confirm button. Default: "Confirm" */
	confirmText?: string;
	/** Text for the cancel button. Default: "Cancel" */
	cancelText?: string;
	onConfirm: () => void;
	onCancel?: () => void;
	/** "danger" renders the confirm button in red. Default: "default" */
	variant?: 'default' | 'danger';
	/** Disable buttons while an async action is in progress */
	isLoading?: boolean;
}

export function ConfirmationModal({
	isOpen,
	onClose,
	title,
	description,
	confirmText = 'Confirm',
	cancelText = 'Cancel',
	onConfirm,
	onCancel,
	variant = 'default',
	isLoading = false,
}: ConfirmationModalProps) {
	const handleCancel = () => {
		onCancel?.();
		onClose();
	};

	const confirmClass =
		variant === 'danger'
			? 'bg-red-500 hover:bg-red-600 text-white'
			: 'bg-indigo-500 hover:bg-indigo-600 text-white';

	return (
		<Modal
			isOpen={isOpen}
			onClose={handleCancel}
			closeOnOutsideClick={!isLoading}
			closeOnEsc={!isLoading}
			className="p-6 w-full max-w-sm mx-4"
		>
			<h2 className="text-base font-semibold text-gray-900 mb-1">{title}</h2>
			{description && (
				<p className="text-sm text-gray-500 mb-5">{description}</p>
			)}
			<div className="flex justify-end gap-2 mt-5">
				<button
					onClick={handleCancel}
					disabled={isLoading}
					className="px-4 py-1.5 text-sm rounded-lg bg-gray-100 text-gray-700 hover:bg-gray-200 transition disabled:opacity-50"
				>
					{cancelText}
				</button>
				<button
					onClick={onConfirm}
					disabled={isLoading}
					className={`px-4 py-1.5 text-sm rounded-lg transition disabled:opacity-50 ${confirmClass}`}
				>
					{isLoading ? 'Loading…' : confirmText}
				</button>
			</div>
		</Modal>
	);
}
