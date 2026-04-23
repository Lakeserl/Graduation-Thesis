'use client';

import { useClerkUser } from '@/components/context/ClerkUserContext';
import { Modal } from '@/components/ui/atoms/Modal';
import { CalibrationStep } from '@/components/ui/informations/CalibrationStep';
import { useEffect, useState } from 'react';
import { FineTuningStep } from './FineTuningStep';

// ─── Types ────────────────────────────────────────────────────────────────────

type ModalStep =
	| 'menu' // Status board: shown when isDismissed is null or false
	| 'calibration' // Body calibration
	| 'finetuning' // Sign-language sample collection + fine-tune
	| 'complete'; // All done — modal self-closes

// ─── Component ────────────────────────────────────────────────────────────────

export interface PreloadRecognitionModalProps {
	isOpen: boolean;
	onClose: () => void;
}

export function PreloadRecognitionModal({
	isOpen,
	onClose,
}: PreloadRecognitionModalProps) {
	const {
		user,
		isPreloadRecognitionLoading,
		setIsPreloadRecognitionDismissed,
		preloadRecognition,
		fetchUserPreloadRecognition,
	} = useClerkUser();

	const isDismissed = user?.isPreloadRecognitionDismissed as boolean | null;
	/**
	 * null means the fetch to the server failed.
	 * Both action buttons are disabled when either value is null.
	 */
	const fetchFailed = user?.isCalibrated === null || user?.isFineTuned === null;

	const [step, setStep] = useState<ModalStep | null>(null);
	const [savingDismiss, setSavingDismiss] = useState(false);
	const [dismissError, setDismissError] = useState<string | null>(null);

	// ── Determine which step to start at ──────────────────────────────────────
	useEffect(() => {
		if (!isOpen || !user) return;
		if (isPreloadRecognitionLoading) return;

		if (isDismissed === true) return; // Already dismissed — skip

		// null = first-time user, false = opted in → show status board
		setStep('menu');
	}, [isOpen, user, isPreloadRecognitionLoading, isDismissed]);

	// Auto-close when complete
	useEffect(() => {
		if (step === 'complete') {
			onClose();
			setStep(null);
		}
	}, [step, onClose]);

	// ── Handlers ──────────────────────────────────────────────────────────────

	/** Bottom-of-menu button: saves true if null (dismiss), closes if false */
	const handleSave = async () => {
		setSavingDismiss(true);
		setDismissError(null);
		try {
			if (isDismissed === null)
				await setIsPreloadRecognitionDismissed(true, true);
			else await setIsPreloadRecognitionDismissed(true);
			setStep('complete');
			onClose();
		} catch {
			setDismissError('Không thể lưu thông tin. Vui lòng thử lại.');
		} finally {
			setSavingDismiss(false);
		}
	};

	const handleCalibrationDone = (success: boolean) => {
		if (success && !preloadRecognition.isCalibrated) {
			fetchUserPreloadRecognition();
		}
		setStep('menu');
	};

	const handleFineTuneDone = (success: boolean) => {
		if (success && !preloadRecognition.isFineTuned) {
			fetchUserPreloadRecognition();
		}
		setStep('menu');
	};

	// ── Derived ───────────────────────────────────────────────────────────────

	const isLoadingState = isPreloadRecognitionLoading;

	// ── Render ────────────────────────────────────────────────────────────────

	return (
		<Modal
			isOpen={isOpen}
			onClose={() => {}}
			closeOnOutsideClick={false}
			closeOnEsc={false}
			showCloseButton={false}
			className={`p-6 w-full mx-4 max-w-4xl`}
			zIndex={60}
		>
			{/* Global loading state */}
			{isLoadingState && (
				<div className="flex flex-col items-center gap-3 py-10">
					<div className="w-10 h-10 border-4 border-indigo-200 border-t-indigo-600 rounded-full animate-spin" />
					<p className="text-sm text-gray-500">Đang khởi tạo…</p>
				</div>
			)}

			{/* Menu — status board */}
			{step === 'menu' && !isLoadingState && (
				<div className="flex flex-col gap-5">
					<div className="text-center">
						<div className="text-3xl mb-2">⚙️</div>
						<h2 className="text-xl font-bold text-gray-900">
							Hiệu chỉnh nhận diện ký hiệu
						</h2>
						<p className="text-sm text-gray-500 mt-1">
							Thực hiện các bước bên dưới để tối ưu hoá độ chính xác nhận diện
							cho bạn.
						</p>
					</div>

					{/* Server fetch failed warning */}
					{fetchFailed && (
						<div className="bg-yellow-50 border border-yellow-200 rounded-xl p-3 text-sm text-yellow-800">
							Không thể tải trạng thái từ máy chủ. Các bước hiệu chỉnh tạm thời
							không khả dụng.
						</div>
					)}

					{/* Calibration row */}
					<div className="flex items-center justify-between gap-4 rounded-xl border border-gray-200 p-4">
						<div className="flex items-center gap-3">
							<span className="text-2xl">
								{user?.isCalibrated === null
									? '⚠️'
									: user?.isCalibrated
										? '✅'
										: '⏳'}
							</span>
							<div>
								<p className="font-semibold text-gray-800">Hiệu chỉnh cơ thể</p>
								<p className="text-xs text-gray-500">
									{user?.isCalibrated === null
										? 'Không thể tải trạng thái'
										: user?.isCalibrated
											? 'Đã hoàn thành'
											: 'Chưa thực hiện'}
								</p>
							</div>
						</div>
						<button
							onClick={() => setStep('calibration')}
							disabled={fetchFailed}
							className="shrink-0 px-4 py-2 rounded-lg bg-indigo-600 text-white text-sm font-semibold hover:bg-indigo-700 transition disabled:opacity-40 disabled:cursor-not-allowed"
						>
							{user?.isCalibrated ? 'Hiệu chỉnh lại' : 'Bắt đầu'}
						</button>
					</div>

					{/* Fine-tuning row */}
					<div className="flex items-center justify-between gap-4 rounded-xl border border-gray-200 p-4">
						<div className="flex items-center gap-3">
							<span className="text-2xl">
								{user?.isFineTuned === null
									? '⚠️'
									: user?.isFineTuned
										? '✅'
										: '⏳'}
							</span>
							<div>
								<p className="font-semibold text-gray-800">
									Thu thập mẫu ký hiệu
								</p>
								<p className="text-xs text-gray-500">
									{user?.isFineTuned === null
										? 'Không thể tải trạng thái'
										: user?.isFineTuned
											? 'Đã hoàn thành'
											: 'Chưa thực hiện'}
								</p>
							</div>
						</div>
						<button
							onClick={() => setStep('finetuning')}
							disabled={fetchFailed}
							className="shrink-0 px-4 py-2 rounded-lg bg-indigo-600 text-white text-sm font-semibold hover:bg-indigo-700 transition disabled:opacity-40 disabled:cursor-not-allowed"
						>
							{user?.isFineTuned ? 'Thu thập lại' : 'Bắt đầu'}
						</button>
					</div>

					{dismissError && (
						<p className="text-sm text-center text-red-500">{dismissError}</p>
					)}

					{/* Save / Close */}
					<button
						onClick={handleSave}
						disabled={savingDismiss}
						className="w-full py-3 rounded-xl border-2 border-gray-200 text-gray-700 font-semibold hover:border-gray-300 hover:bg-gray-50 transition disabled:opacity-40"
					>
						{isDismissed === null ? 'Bỏ qua và làm sau' : 'Đóng'}
					</button>
				</div>
			)}

			{/* Calibration step */}
			{step === 'calibration' && !isLoadingState && (
				<CalibrationStep
					enabled={step === 'calibration'}
					onDone={() => handleCalibrationDone(true)}
					onCancel={() => handleCalibrationDone(false)}
				/>
			)}

			{/* Fine-tuning step */}
			{step === 'finetuning' && !isLoadingState && (
				<FineTuningStep
					enabled={step === 'finetuning'}
					onDone={() => handleFineTuneDone(true)}
					onCancel={() => handleFineTuneDone(false)}
				/>
			)}
		</Modal>
	);
}
