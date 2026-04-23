'use client';

import { getUserPreloadRecognition } from '@/lib/api/backend.api';
import { useAuth, useUser } from '@clerk/nextjs';
import {
	createContext,
	useCallback,
	useContext,
	useEffect,
	useMemo,
	useState,
} from 'react';
import { UserArea } from '../../../.prisma/generated';

type AppUserContextValue = {
	user:
		| ({
				bio?: string;
				area?: UserArea;
				/** null = not asked yet; true/false = user answered */
				isPreloadRecognitionDismissed: boolean | null;
				/** Whether the user has completed body calibration */
				isCalibrated: boolean | null;
				/** Whether the user has completed sign-language fine-tuning */
				isFineTuned: boolean | null;
		  } & ReturnType<typeof useUser>['user'])
		| null;
	isPreloadRecognitionLoading: boolean;
	setIsPreloadRecognitionDismissed: (
		isDismissed: boolean | null,
		/** When false, only updates local state — does NOT persist to Clerk. Default: true */
		save?: boolean
	) => Promise<void>;
	setLocalDismissedOverride: (value: boolean | null | undefined) => void;
	preloadRecognition: {
		isCalibrated: boolean | null;
		isFineTuned: boolean | null;
	};
	fetchUserPreloadRecognition: () => Promise<void>;
};

const UserContext = createContext<AppUserContextValue | null>(null);

export function ClerkUserProvider({ children }: { children: React.ReactNode }) {
	const { user } = useUser();
	const { getToken } = useAuth();

	const [isPreloadRecognitionLoading, setIsPreloadRecognitionLoading] =
		useState(true);
	/** Temporary in-memory override for isPreloadRecognitionDismissed.
	 *  `undefined` = no override (use Clerk value); `null | boolean` = local-only override. */
	const [localDismissedOverride, setLocalDismissedOverride] = useState<
		boolean | null | undefined
	>(undefined);
	const [preloadRecognition, setPreloadRecognition] = useState<{
		isCalibrated: boolean | null;
		isFineTuned: boolean | null;
	}>({
		isCalibrated: null,
		isFineTuned: null,
	});

	const fetchUserPreloadRecognition = useCallback(async () => {
		if (!user) return;
		const token = await getToken();
		if (!token) return;

		try {
			const res = await getUserPreloadRecognition({
				userId: user.id,
				token: token,
			});
			if (!res.ok) throw new Error(res.statusText || res.status.toString());
			const data = await res.json();

			setPreloadRecognition({
				isCalibrated: data.is_calibrated,
				isFineTuned: data.is_finetuned,
			});
		} catch (error) {
			console.error(
				'[ClerkUserContext] Failed to fetch user profile preload recognition',
				error
			);
		} finally {
			setIsPreloadRecognitionLoading(false);
		}
	}, [getToken, user]);

	/**
	 * Fetch user profile data and update preloadRecognition state
	 */
	useEffect(() => {
		fetchUserPreloadRecognition();
	}, [fetchUserPreloadRecognition]);

	const appUser = useMemo(() => {
		if (!user) return null;
		const unsafeBio = user.unsafeMetadata?.bio;
		const publicArea = user.publicMetadata?.area;
		const unsafeIsPreloadRecognitionDismissed =
			user.unsafeMetadata?.isPreloadRecognitionDismissed ?? null;

		return {
			...user,
			bio: typeof unsafeBio === 'string' ? unsafeBio : '',
			area: publicArea as UserArea | undefined,
			isPreloadRecognitionDismissed: (localDismissedOverride !== undefined
				? localDismissedOverride
				: unsafeIsPreloadRecognitionDismissed) as boolean | null,
			isCalibrated: preloadRecognition.isCalibrated,
			isFineTuned: preloadRecognition.isFineTuned,
		} as NonNullable<AppUserContextValue['user']>;
	}, [user, preloadRecognition, localDismissedOverride]);

	const setIsPreloadRecognitionDismissed = useCallback(
		async (isDismissed: boolean | null, save = false) => {
			// Always update local state immediately for instant UI response
			setLocalDismissedOverride(isDismissed);

			if (!save) return;

			if (!user) return;
			try {
				await user.update({
					unsafeMetadata: {
						...user.unsafeMetadata,
						isPreloadRecognitionDismissed: isDismissed,
					},
				});
				// Clear override — Clerk user object now carries the persisted value
				setLocalDismissedOverride(undefined);
			} catch (error) {
				console.error(
					'[ClerkUserContext] Failed to update isPreloadRecognitionDismissed',
					error
				);
				// Revert on failure
				setLocalDismissedOverride(undefined);
			}
		},
		[user]
	);

	return (
		<UserContext.Provider
			value={{
				user: appUser,
				isPreloadRecognitionLoading,
				setIsPreloadRecognitionDismissed,
				setLocalDismissedOverride,
				preloadRecognition,
				fetchUserPreloadRecognition,
			}}
		>
			{children}
		</UserContext.Provider>
	);
}

export function useClerkUser() {
	const ctx = useContext(UserContext);
	if (!ctx) {
		throw new Error('useClerkUser must be used inside ClerkUserProvider');
	}
	return ctx;
}
