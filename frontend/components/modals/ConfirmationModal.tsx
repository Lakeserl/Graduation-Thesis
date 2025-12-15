interface ConfirmationModalProps {
	isOpen: boolean;
	onClose: () => void;
	onConfirm: () => void;
	title: string;
	message: string;
	confirmText?: string;
	cancelText?: string;
	confirmButtonClass?: string;
	cancelButtonClass?: string;
	isLoading?: boolean;
}

export default function ConfirmationModal({
	isOpen,
	onClose,
	onConfirm,
	title,
	message,
	confirmText = 'Confirm',
	cancelText = 'Cancel',
	confirmButtonClass = 'bg-indigo-600 text-white hover:bg-indigo-700',
	cancelButtonClass = 'bg-gray-200 text-gray-700 hover:bg-gray-300',
	isLoading = false,
}: ConfirmationModalProps) {
	if (!isOpen) return null;

	return (
		<div
			className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm animate-fade-in"
			onClick={onClose}
		>
			<div
				className="bg-white rounded-2xl shadow-2xl w-full max-w-md overflow-hidden animate-scale-in"
				onClick={(e) => e.stopPropagation()}
			>
				{/* Modal Header */}
				<div className="p-6 border-b">
					<h2 className="text-xl font-bold text-gray-900">{title}</h2>
				</div>

				{/* Modal Body */}
				<div className="p-6">
					<p className="text-gray-600">{message}</p>
				</div>

				{/* Modal Footer */}
				<div className="p-6 bg-gray-50 flex justify-end gap-3">
					<button
						onClick={onClose}
						disabled={isLoading}
						className={`px-4 py-2 rounded-lg font-medium transition disabled:opacity-50 ${cancelButtonClass}`}
					>
						{cancelText}
					</button>
					<button
						onClick={onConfirm}
						disabled={isLoading}
						className={`px-4 py-2 rounded-lg font-medium transition disabled:opacity-50 ${confirmButtonClass}`}
					>
						{isLoading ? 'Processing...' : confirmText}
					</button>
				</div>
			</div>
		</div>
	);
}
