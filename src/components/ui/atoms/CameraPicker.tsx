'use client';

import {
	MediaDeviceEntry,
	PermissionState,
} from '@/components/context/MediaDevicesContext';
import { ChevronDownSVG } from '@/components/svg/ChevronDownSVG';
import { VideoCallSVG } from '@/components/svg/VideoCallSVG';
import { useEffect, useRef, useState } from 'react';

interface CameraPickerProps {
	cameras: MediaDeviceEntry[];
	selectedId: string | null;
	permissionState: PermissionState;
	isEnumerating: boolean;
	onSelect: (deviceId: string) => void;
	onRequestPermissions: () => Promise<'granted' | 'denied'>;
	isDisabled?: boolean;
}

export function CameraPicker({
	cameras,
	selectedId,
	permissionState,
	isEnumerating,
	onSelect,
	onRequestPermissions,
	isDisabled = false,
}: CameraPickerProps) {
	const [open, setOpen] = useState(false);
	const containerRef = useRef<HTMLDivElement>(null);

	useEffect(() => {
		if (!open) return;
		const handler = (e: MouseEvent) => {
			if (
				containerRef.current &&
				!containerRef.current.contains(e.target as Node)
			) {
				setOpen(false);
			}
		};
		document.addEventListener('mousedown', handler);
		return () => document.removeEventListener('mousedown', handler);
	}, [open]);

	useEffect(() => {
		if (isDisabled && open) queueMicrotask(() => setOpen(false));
	}, [isDisabled, open, setOpen]);

	const handleOpen = async () => {
		if (permissionState === 'denied' || permissionState === 'idle') {
			await onRequestPermissions();
		}
		setOpen((prev) => !prev);
	};

	const selectedLabel =
		cameras.find((c) => c.deviceId === selectedId)?.label ?? 'Chọn camera';

	return (
		<div ref={containerRef} className="relative flex items-center shrink-0">
			<button
				onClick={handleOpen}
				aria-expanded={open}
				aria-label="Chọn thiết bị camera"
				className="flex items-center gap-1.5 px-3 py-1.5 text-xs rounded-xl bg-gray-200 hover:bg-gray-300 text-gray-700 transition disabled:bg-gray-50"
				disabled={isDisabled}
			>
				<VideoCallSVG className="h-3.5 w-3.5 text-gray-500 shrink-0" />
				<span className="max-w-20 sm:max-w-45 truncate">{selectedLabel}</span>
				<ChevronDownSVG
					className={`h-3 w-3 text-gray-400 shrink-0 transition-transform duration-200 ${open ? 'rotate-180' : ''}`}
				/>
			</button>

			{open && (
				<div
					className="absolute bottom-full mb-2 right-0 z-50 min-w-52 max-w-72 w-max bg-white border border-gray-200 rounded-xl shadow-lg shadow-black/10 overflow-hidden"
					role="dialog"
					aria-label="Chọn camera"
				>
					<p className="px-3 pt-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-gray-400">
						Camera
					</p>

					{permissionState === 'denied' ? (
						<div className="px-3 pb-3">
							<p className="text-xs text-red-500 leading-relaxed mb-1.5">
								Quyền truy cập bị từ chối. Vui lòng cho phép camera trong cài
								đặt trình duyệt.
							</p>
							<button
								onClick={onRequestPermissions}
								className="text-xs text-indigo-500 underline underline-offset-2"
							>
								Yêu cầu lại
							</button>
						</div>
					) : isEnumerating || permissionState === 'pending' ? (
						<p className="px-3 py-2 text-xs text-gray-400 animate-pulse">
							Đang tải thiết bị…
						</p>
					) : cameras.length === 0 ? (
						<p className="px-3 py-2 text-xs text-gray-400">
							Không tìm thấy camera.
						</p>
					) : (
						<ul role="listbox" className="py-1">
							{cameras.map((c) => (
								<li
									key={c.deviceId}
									role="option"
									aria-selected={c.deviceId === selectedId}
									onClick={() => {
										onSelect(c.deviceId);
										setOpen(false);
									}}
									className={`flex items-center gap-2 px-3 py-2 text-xs cursor-pointer transition rounded-lg mx-1 ${
										c.deviceId === selectedId
											? 'bg-indigo-50 text-indigo-700'
											: 'text-gray-700 hover:bg-gray-100'
									}`}
								>
									<span
										className={`w-1.5 h-1.5 rounded-full shrink-0 ${
											c.deviceId === selectedId
												? 'bg-indigo-500'
												: 'bg-transparent'
										}`}
									/>
									<span className="truncate">{c.label}</span>
								</li>
							))}
						</ul>
					)}
				</div>
			)}
		</div>
	);
}
