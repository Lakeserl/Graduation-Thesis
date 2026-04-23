'use client';

import { useClerkUser } from '@/components/context/ClerkUserContext';
import { Modal } from '@/components/ui/atoms/Modal';
import { CalibrationStep } from '@/components/ui/informations/CalibrationStep';
import { useEffect, useState } from 'react';
import { NoticeModal } from '../atoms/NoticeModal';

// ─── Types ────────────────────────────────────────────────────────────────────

type ModalStep =
	| 'deaf-new' // Step 1: ask user want to calibrate for better recognition when isPreloadRecognitionDismissed is null
	| 'deaf-status' // Step 1: this is for user when isPreloadRecognitionDismissed is false
	| 'calibration' // Step 2: body calibration
	| 'finetuning' // Step 3: sign-language sample collection + fine-tune
	| 'complete'; // all done — modal self-closes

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
	} = useClerkUser();

	/**
	 * When this is false, meaning user is in "deaf-status" step,
	 * and in deaf-status, user free to choose which step to continue
	 * without close the modal until user want to close it
	 */
	const isDismissed = user?.isPreloadRecognitionDismissed as boolean | null;

	const [step, setStep] = useState<ModalStep | null>(null);
	const [savingDismiss, setSavingDismiss] = useState(false);
	const [dismissError, setDismissError] = useState<string | null>(null);
	const [forceCloseOnNotice, setForceCloseOnNotice] = useState<string | null>(
		null
	);

	// ── Determine which step to start at ──────────────────────────────────────
	useEffect(() => {
		if (!isOpen || !user) return;

		// Still fetching preload data — wait
		if (isPreloadRecognitionLoading) return;

		if (
			user.isCalibrated === null ||
			user.isFineTuned === null ||
			isDismissed === true
		) {
			// Server not responding with expected data — just skip the flow to avoid blocking the user
			// or Incase user has already dismissed before, we won't ask again and just check calibration + fine-tuning status
			return;
		}

		if (isDismissed === null) {
			// Haven't been asked yet → show preload recognition benefits + ask if they want to calibrate
			setStep('deaf-new');
			return;
		}

		if (isDismissed === false) {
			// This will be called to change value to show modal temporaryly when user click "Hiệu chỉnh lại" in profile setting
			setStep('deaf-status');
			return;
		}

		// Everything done
		setStep('complete');
	}, [isOpen, user, isPreloadRecognitionLoading, isDismissed]);

	// Auto-close when complete
	useEffect(() => {
		if (step === 'complete') {
			onClose();
			setStep(null); // Reset step for next time modal opens
		}
	}, [step, onClose]);

	// ── Handlers ──────────────────────────────────────────────────────────────

	const handleDeafNewYes = async () => {
		setSavingDismiss(true);
		setDismissError(null);
		try {
			await setIsPreloadRecognitionDismissed(false);
			// After saving, check next required step
			setStep('calibration');
		} catch {
			setDismissError('Không thể lưu thông tin. Vui lòng thử lại.');
		} finally {
			setSavingDismiss(false);
		}
	};

	const handleDeafNewNo = async () => {
		setSavingDismiss(true);
		setDismissError(null);
		try {
			await setIsPreloadRecognitionDismissed(true);
			setStep('complete');
		} catch {
			setDismissError('Không thể lưu thông tin. Vui lòng thử lại.');
		} finally {
			setSavingDismiss(false);
		}
	};

	const handleCalibrationDone = () => {
		if (isDismissed === false) setStep('deaf-status');
		else if (user?.isFineTuned === false) setStep('finetuning');
		else setStep('complete');
	};

	const handleFineTuneDone = () => setStep('complete');
	const handleFineTuneCancel = () => onClose();

	// ── Derived ───────────────────────────────────────────────────────────────

	const isLoadingState = isPreloadRecognitionLoading;

	// ── Render ────────────────────────────────────────────────────────────────

	return (
		<>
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

				{/* Step 1 — Deaf check */}
				{step === 'deaf-new' && !isLoadingState && (
					<div className="flex flex-col gap-5">
						<div className="text-center">
							<div className="text-3xl mb-2">👋</div>
							<h2 className="text-xl font-bold text-gray-900">
								Bạn có phải người Khiếm Thính không?
							</h2>
							<p className="text-sm text-gray-500 mt-1">
								Ứng dụng Sign Connect hỗ trợ nhận diện ngôn ngữ ký hiệu Việt Nam
								(VSL) theo thời gian thực. Để tối ưu hoá độ chính xác cho{' '}
								<strong>phong cách ký hiệu cá nhân</strong> của bạn, chúng tôi
								cần thực hiện hai bước hiệu chỉnh.
							</p>
						</div>

						<div className="bg-indigo-50 rounded-xl p-4 text-sm text-indigo-800 space-y-1">
							<p className="font-semibold">
								Nếu bạn chọn &ldquo;Có&rdquo;, ứng dụng sẽ:
							</p>
							<ul className="list-disc list-inside space-y-0.5 text-indigo-700">
								<li>Đo tỷ lệ cơ thể để hiệu chỉnh nhận diện (≈ 30 giây)</li>
								<li>
									Thu thập mẫu ký hiệu để học mô hình cá nhân (≈ 3–5 phút)
								</li>
							</ul>
							<p className="text-xs text-indigo-600 mt-1">
								Bạn có thể bỏ qua và thực hiện lại bất kỳ lúc nào trong phần cài
								đặt hồ sơ.
							</p>
						</div>

						{dismissError && (
							<p className="text-sm text-center text-red-500">{dismissError}</p>
						)}

						<div className="flex gap-3 justify-center">
							<button
								onClick={handleDeafNewNo}
								disabled={savingDismiss}
								className="flex-1 py-3 rounded-xl border-2 border-gray-200 text-gray-700 font-semibold hover:border-gray-300 hover:bg-gray-50 transition disabled:opacity-40"
							>
								Bỏ qua và thực hiện hiệu chỉnh sau
							</button>
							<button
								onClick={handleDeafNewYes}
								disabled={savingDismiss}
								className="flex-1 py-3 rounded-xl border-2 border-indigo-500 bg-indigo-50 text-indigo-700 font-semibold hover:bg-indigo-100 transition disabled:opacity-40"
							>
								Hiệu chỉnh ngay bây giờ!
							</button>
						</div>
					</div>
				)}

				{/* Step 2 — Calibration */}
				{step === 'calibration' && !isLoadingState && (
					<CalibrationStep
						enabled={step === 'calibration'}
						onDone={handleCalibrationDone}
						onCancel={handleCalibrationDone}
					/>
				)}

				{/* Step 3 — Fine-tuning */}
				{step === 'finetuning' && !isLoadingState && (
					// <FineTuningStep
					// 	onDone={handleFineTuneDone}
					// 	onCancel={handleFineTuneCancel}
					// />
					<></>
				)}
			</Modal>
			<NoticeModal
				isOpen={forceCloseOnNotice !== null}
				onClose={() => {
					setForceCloseOnNotice(null);
					setStep('complete');
				}}
				title="Nhắc nhở"
				description={forceCloseOnNotice ?? 'Không có nhắc nhở nào cụ thể.'}
				okText="Đóng"
				variant="info"
				zIndex={71}
			/>
		</>
	);
}
