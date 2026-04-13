'use client';

import { Modal } from '@/components/ui/atoms/Modal';
import { useCallingConfig } from '@/lib/callingConfig';

// ─── Shared primitive components ──────────────────────────────────────────────

interface SettingsSectionProps {
	title: string;
	children: React.ReactNode;
}

function SettingsSection({ title, children }: SettingsSectionProps) {
	return (
		<div className="space-y-3">
			<h3 className="text-xs font-semibold uppercase tracking-widest text-gray-400">
				{title}
			</h3>
			<div className="space-y-2">{children}</div>
		</div>
	);
}

// ─── Toggle row ───────────────────────────────────────────────────────────────

interface ToggleRowProps {
	label: string;
	description?: string;
	checked: boolean;
	onChange: (next: boolean) => void;
	disabled?: boolean;
	indent?: boolean;
}

function ToggleRow({
	label,
	description,
	checked,
	onChange,
	disabled = false,
	indent = false,
}: ToggleRowProps) {
	return (
		<label
			className={`flex items-start gap-3 rounded-xl px-3 py-2.5 transition-colors cursor-pointer select-none
				${indent ? 'ml-4 border-l-2 border-indigo-500/30' : ''}
				${disabled ? 'opacity-40 cursor-not-allowed' : 'hover:bg-gray-100'}`}
		>
			<div className="flex-1 min-w-0">
				<span className="block text-sm font-medium text-gray-800 leading-tight">
					{label}
				</span>
				{description && (
					<span className="block text-xs text-gray-500 mt-0.5 leading-snug">
						{description}
					</span>
				)}
			</div>

			{/* Toggle pill */}
			<div className="relative mt-0.5 shrink-0">
				<input
					type="checkbox"
					className="sr-only"
					checked={checked}
					disabled={disabled}
					onChange={(e) => !disabled && onChange(e.target.checked)}
				/>
				<div
					className={`w-10 h-6 rounded-full transition-colors duration-200
						${checked && !disabled ? 'bg-indigo-600' : 'bg-gray-300'}`}
				/>
				<div
					className={`absolute top-1 left-1 w-4 h-4 rounded-full bg-white shadow transition-transform duration-200
						${checked ? 'translate-x-4' : 'translate-x-0'}`}
				/>
			</div>
		</label>
	);
}

// ─── Text input row ───────────────────────────────────────────────────────────

interface TextInputRowProps {
	label: string;
	description?: string;
	value: string;
	placeholder?: string;
	onChange: (next: string) => void;
	disabled?: boolean;
	indent?: boolean;
}

/** A labelled text-input settings row — exported for external use. */
export function TextInputRow({
	label,
	description,
	value,
	placeholder,
	onChange,
	disabled = false,
	indent = false,
}: TextInputRowProps) {
	return (
		<div
			className={`flex flex-col gap-1.5 rounded-xl px-3 py-2.5
				${indent ? 'ml-4 border-l-2 border-indigo-500/30' : ''}
				${disabled ? 'opacity-40' : ''}`}
		>
			<div>
				<span className="block text-sm font-medium text-gray-800 leading-tight">
					{label}
				</span>
				{description && (
					<span className="block text-xs text-gray-500 mt-0.5 leading-snug">
						{description}
					</span>
				)}
			</div>
			<input
				type="text"
				value={value}
				placeholder={placeholder}
				disabled={disabled}
				onChange={(e) => onChange(e.target.value)}
				className="w-full rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-sm text-gray-800 placeholder-gray-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:cursor-not-allowed"
			/>
		</div>
	);
}

// ─── Main component ───────────────────────────────────────────────────────────

interface CallingSettingsModalProps {
	isOpen: boolean;
	onClose: () => void;
}

export function CallingSettingsModal({
	isOpen,
	onClose,
}: CallingSettingsModalProps) {
	const { config, setConfig } = useCallingConfig();

	return (
		<Modal
			isOpen={isOpen}
			onClose={onClose}
			closeOnOutsideClick
			closeOnEsc
			showCloseButton
			zIndex={9999}
			className="w-full max-w-sm mx-4 overflow-hidden"
		>
			{/* Header */}
			<div className="px-5 pt-5 pb-3 border-b border-gray-100">
				<h2 className="text-base font-semibold text-gray-900">
					Cài đặt cuộc gọi
				</h2>
				<p className="text-xs text-gray-500 mt-0.5">
					Các tùy chọn được lưu tự động.
				</p>
			</div>

			{/* Body */}
			<div className="px-4 py-4 space-y-5 max-h-[70vh] overflow-y-auto">
				{/* ── Accessibility ── */}
				<SettingsSection title="Trợ năng">
					<ToggleRow
						label="Phát hiện cử chỉ bằng máy học"
						description="Thêm phát hiện cử chỉ bằng máy học vào video cục bộ của bạn. Được khuyến nghị nếu bạn là người khiếm thính."
						checked={config.landmarkDetectionEnabled}
						onChange={(v) => setConfig('landmarkDetectionEnabled', v)}
					/>

					{config.landmarkDetectionEnabled && (
						<ToggleRow
							label="Hiển thị bản xem trước cử chỉ riêng biệt"
							description="Hiển thị một cửa sổ xem trước thứ hai hiển thị luồng cử chỉ đã được chú thích."
							checked={config.landmarkPreviewEnabled}
							onChange={(v) => setConfig('landmarkPreviewEnabled', v)}
							indent
						/>
					)}

					{/* Speech-to-text for hearing users */}
					<ToggleRow
						label="Chuyển giọng nói thành văn bản"
						description="Nhận dạng giọng nói tiếng Việt của bạn và gửi phụ đề thời gian thực đến người dùng điếc ở đầu kia cuộc gọi."
						checked={config.speechToTextEnabled}
						onChange={(v) => setConfig('speechToTextEnabled', v)}
					/>
				</SettingsSection>

				{/* ── Subtitles ── */}
				<SettingsSection title="Phụ đề">
					{/* Sign-language self-subtitle */}
					<ToggleRow
						label="Hiển thị phụ đề ngôn ngữ ký hiệu hoặc giọng nói thành văn bản (của bạn)"
						description="Hiển thị văn bản được AI nhận dạng từ cử chỉ ký hiệu của bạn hoặc giọng nói thành văn bản ngay trên màn hình để bạn có thể xác nhận."
						checked={config.signLanguageSubtitleEnabled}
						onChange={(v) => setConfig('signLanguageSubtitleEnabled', v)}
					/>
				</SettingsSection>
			</div>
		</Modal>
	);
}
