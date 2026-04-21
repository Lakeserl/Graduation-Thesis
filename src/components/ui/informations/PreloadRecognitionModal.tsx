'use client';

import { Modal } from '@/components/ui/atoms/Modal';
import { useClerkUser } from '@/components/context/ClerkUserContext';
import { CalibrationStep } from '@/components/ui/informations/CalibrationStep';
import { FineTuningStep } from '@/components/ui/informations/FineTuningStep';
import { useAuth } from '@clerk/nextjs';
import { useEffect, useState } from 'react';
import { UserArea } from '../../../../.prisma/generated';

// ─── Types ────────────────────────────────────────────────────────────────────

type ModalStep =
	| 'deaf-check' // Step 1: is the user deaf?
	| 'calibration' // Step 2: body calibration
	| 'finetuning' // Step 3: sign-language sample collection + fine-tune
	| 'complete'; // all done — modal self-closes

// Prisma UserArea → backend region string mapping
const AREA_TO_REGION: Record<UserArea, 'bac' | 'nam' | 'trung'> = {
	Bac: 'bac',
	Nam: 'nam',
	Trung: 'trung',
};

// ─── Component ────────────────────────────────────────────────────────────────

export interface PreloadRecognitionModalProps {
	isOpen: boolean;
	onClose: () => void;
}

export function PreloadRecognitionModal({
	isOpen,
	onClose,
}: PreloadRecognitionModalProps) {
	const { user, isPreloadRecognitionLoading, setIsDeaf } = useClerkUser();
	const { getToken } = useAuth();

	const [step, setStep] = useState<ModalStep | null>(null);
	const [token, setToken] = useState<string | null>(null);
	const [tokenLoading, setTokenLoading] = useState(false);
	const [savingDeaf, setSavingDeaf] = useState(false);
	const [deafError, setDeafError] = useState<string | null>(null);

	// ── Determine which step to start at ──────────────────────────────────────
	useEffect(() => {
		if (!isOpen || !user) return;

		// Still fetching preload data — wait
		if (isPreloadRecognitionLoading) return;

		const isDeaf = user.isDeaf as boolean | null;

		if (isDeaf === null) {
			// Haven't been asked yet → show deaf check
			setStep('deaf-check');
			return;
		}

		if (isDeaf === false) {
			// Not deaf — nothing to do
			setStep('complete');
			return;
		}

		// isDeaf === true → check calibration + finetuning
		if (!user.isCalibrated) {
			setStep('calibration');
			return;
		}

		if (!user.isFineTuned) {
			setStep('finetuning');
			return;
		}

		// Everything done
		setStep('complete');
	}, [isOpen, user, isPreloadRecognitionLoading]);

	// Auto-close when complete
	useEffect(() => {
		if (step === 'complete') {
			onClose();
		}
	}, [step, onClose]);

	// Fetch Clerk JWT when we know we'll need the WS connections
	useEffect(() => {
		if (
			!isOpen ||
			step === null ||
			step === 'deaf-check' ||
			step === 'complete'
		)
			return;
		if (token || tokenLoading) return;

		const fetch = async () => {
			setTokenLoading(true);
			try {
				const t = await getToken();
				setToken(t);
			} finally {
				setTokenLoading(false);
			}
		};

		fetch();
	}, [isOpen, step, token, tokenLoading, getToken]);

	// ── Handlers ──────────────────────────────────────────────────────────────

	const handleDeafYes = async () => {
		setSavingDeaf(true);
		setDeafError(null);
		try {
			await setIsDeaf(true);
			// After saving, check next required step
			if (!user?.isCalibrated) {
				setStep('calibration');
			} else if (!user?.isFineTuned) {
				setStep('finetuning');
			} else {
				setStep('complete');
			}
		} catch {
			setDeafError('Không thể lưu thông tin. Vui lòng thử lại.');
		} finally {
			setSavingDeaf(false);
		}
	};

	const handleDeafNo = async () => {
		setSavingDeaf(true);
		setDeafError(null);
		try {
			await setIsDeaf(false);
			setStep('complete');
		} catch {
			setDeafError('Không thể lưu thông tin. Vui lòng thử lại.');
		} finally {
			setSavingDeaf(false);
		}
	};

	const handleCalibrationDone = () => {
		if (!user?.isFineTuned) {
			setStep('finetuning');
		} else {
			setStep('complete');
		}
	};

	const handleCalibrationCancel = () => {
		// Skip calibration → check if fine-tuning is also needed
		if (!user?.isFineTuned) {
			setStep('finetuning');
		} else {
			onClose();
		}
	};

	const handleFineTuneDone = () => setStep('complete');
	const handleFineTuneCancel = () => onClose();

	// ── Derived ───────────────────────────────────────────────────────────────

	const region = user?.area ? AREA_TO_REGION[user.area] : null;

	const isLoadingState =
		!step ||
		step === 'complete' ||
		isPreloadRecognitionLoading ||
		(step !== 'deaf-check' && (tokenLoading || !token)) ||
		(step === 'calibration' && !region);

	// ── Render ────────────────────────────────────────────────────────────────

	return (
		<Modal
			isOpen={isOpen}
			onClose={() => {}}
			closeOnOutsideClick={false}
			closeOnEsc={false}
			showCloseButton={false}
			className="p-6 w-full max-w-2xl mx-4"
			zIndex={60}
		>
			{/* Global loading state */}
			{isLoadingState && (
				<div className="flex flex-col items-center gap-3 py-10">
					<div className="w-10 h-10 border-4 border-indigo-200 border-t-indigo-600 rounded-full animate-spin" />
					<p className="text-sm text-gray-500">Đang chuẩn bị…</p>
				</div>
			)}

			{/* Step 1 — Deaf check */}
			{step === 'deaf-check' && !isLoadingState && (
				<div className="flex flex-col gap-5">
					<div className="text-center">
						<div className="text-3xl mb-2">👋</div>
						<h2 className="text-xl font-bold text-gray-900">
							Bạn có phải người Khiếm Thính không?
						</h2>
						<p className="text-sm text-gray-500 mt-1">
							Ứng dụng Sign Connect hỗ trợ nhận diện ngôn ngữ ký hiệu Việt Nam
							(VSL) theo thời gian thực. Để tối ưu hoá độ chính xác cho{' '}
							<strong>phong cách ký hiệu cá nhân</strong> của bạn, chúng tôi cần
							thực hiện hai bước hiệu chỉnh.
						</p>
					</div>

					<div className="bg-indigo-50 rounded-xl p-4 text-sm text-indigo-800 space-y-1">
						<p className="font-semibold">
							Nếu bạn chọn &ldquo;Có&rdquo;, ứng dụng sẽ:
						</p>
						<ul className="list-disc list-inside space-y-0.5 text-indigo-700">
							<li>Đo tỷ lệ cơ thể để hiệu chỉnh nhận diện (≈ 30 giây)</li>
							<li>Thu thập mẫu ký hiệu để học mô hình cá nhân (≈ 3–5 phút)</li>
						</ul>
						<p className="text-xs text-indigo-600 mt-1">
							Bạn có thể bỏ qua và thực hiện lại bất kỳ lúc nào trong phần cài
							đặt hồ sơ.
						</p>
					</div>

					{deafError && (
						<p className="text-sm text-center text-red-500">{deafError}</p>
					)}

					<div className="flex gap-3 justify-center">
						<button
							onClick={handleDeafNo}
							disabled={savingDeaf}
							className="flex-1 py-3 rounded-xl border-2 border-gray-200 text-gray-700 font-semibold hover:border-gray-300 hover:bg-gray-50 transition disabled:opacity-40"
						>
							Không, tôi không phải người Khiếm Thính
						</button>
						<button
							onClick={handleDeafYes}
							disabled={savingDeaf}
							className="flex-1 py-3 rounded-xl border-2 border-indigo-500 bg-indigo-50 text-indigo-700 font-semibold hover:bg-indigo-100 transition disabled:opacity-40"
						>
							{savingDeaf ? 'Đang lưu…' : 'Có, tôi là người Khiếm Thính'}
						</button>
					</div>
				</div>
			)}

			{/* Step 2 — Calibration */}
			{step === 'calibration' && !isLoadingState && token && region && (
				<CalibrationStep
					token={token}
					region={region}
					onDone={handleCalibrationDone}
					onCancel={handleCalibrationCancel}
				/>
			)}

			{/* Step 3 — Fine-tuning */}
			{step === 'finetuning' && !isLoadingState && token && (
				<FineTuningStep
					token={token}
					onDone={handleFineTuneDone}
					onCancel={handleFineTuneCancel}
				/>
			)}
		</Modal>
	);
}
