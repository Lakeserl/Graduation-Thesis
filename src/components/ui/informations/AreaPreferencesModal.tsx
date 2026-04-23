'use client';

import { Modal } from '@/components/ui/atoms/Modal';
import Constants from '@/lib/constants/Contants';
import { useUser } from '@clerk/nextjs';
import { useState } from 'react';
import { UserArea } from '../../../../.prisma/generated';

interface AreaPreferencesModalProps {
	isOpen: boolean;
	/** Called after the area is successfully saved */
	onSuccess: (area: UserArea) => void;
	/** When mode is 'force', the user cannot dismiss without picking an area */
	mode?: 'force' | 'change';
	onClose?: () => void;
}

export function AreaPreferencesModal({
	isOpen,
	onSuccess,
	mode = 'force',
	onClose,
}: AreaPreferencesModalProps) {
	const { user } = useUser();
	const [selected, setSelected] = useState<UserArea | null>(null);
	const [saving, setSaving] = useState(false);
	const [error, setError] = useState<string | null>(null);

	const canDismiss = mode === 'change';

	const handleConfirm = async () => {
		if (!selected) return;
		setSaving(true);
		setError(null);
		try {
			const res = await fetch('/api/user/area-preferences', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ area: selected }),
			});

			if (!res.ok) {
				const data = await res.json().catch(() => ({}));
				throw new Error(data?.message ?? 'Failed to save area preference.');
			}

			// Refetch Clerk session so publicMetadata is up to date on the frontend
			await user?.reload();

			onSuccess(selected);
		} catch (err) {
			setError(err instanceof Error ? err.message : 'Something went wrong.');
		} finally {
			setSaving(false);
		}
	};

	return (
		<Modal
			isOpen={isOpen}
			onClose={canDismiss ? (onClose ?? (() => {})) : () => {}}
			closeOnOutsideClick={canDismiss}
			closeOnEsc={canDismiss}
			showCloseButton={canDismiss}
			className="p-6 w-full max-w-md mx-4"
		>
			<div className="text-center mb-6">
				<div className="text-3xl mb-2">🗺️</div>
				<h2 className="text-xl font-bold text-gray-900">
					{mode === 'force' ? 'Chọn khu vực của bạn' : 'Thay đổi khu vực'}
				</h2>
				<p className="text-sm text-gray-500 mt-1">
					{mode === 'force'
						? 'Vui lòng chọn khu vực phương ngữ để tiếp tục sử dụng ứng dụng.'
						: 'Chọn khu vực phương ngữ ký hiệu bạn muốn sử dụng.'}
				</p>
			</div>

			<div className="space-y-3">
				{Constants.USER_AREA_INFO.map((a) => {
					const isActive = selected === a.value;
					return (
						<button
							key={a.value}
							onClick={() => setSelected(a.value)}
							className={`w-full text-left px-4 py-3 rounded-xl border-2 transition-all ${
								isActive
									? 'border-indigo-500 bg-indigo-50'
									: 'border-gray-200 hover:border-indigo-300 hover:bg-gray-50'
							}`}
						>
							<span className="block font-semibold text-gray-800">
								{a.label}
							</span>
							<span className="block text-xs text-gray-500 mt-0.5">
								{a.description}
							</span>
						</button>
					);
				})}
			</div>

			{error && (
				<p className="mt-4 text-sm text-center text-red-500">{error}</p>
			)}

			<button
				onClick={handleConfirm}
				disabled={!selected || saving}
				className="mt-6 w-full bg-indigo-600 text-white py-2.5 rounded-xl font-semibold hover:bg-indigo-700 transition disabled:opacity-40 disabled:cursor-not-allowed"
			>
				{saving ? 'Đang lưu…' : 'Xác nhận'}
			</button>
		</Modal>
	);
}
