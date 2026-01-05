'use client';

import { useUser } from '@clerk/nextjs';
import { createContext, useContext, useMemo } from 'react';

type AppUserContextValue = {
	user:
		| ({
				bio?: string;
		  } & ReturnType<typeof useUser>['user'])
		| null;
};

const UserContext = createContext<AppUserContextValue | null>(null);

export function ClerkUserProvider({ children }: { children: React.ReactNode }) {
	const { user } = useUser();

	const appUser = useMemo(() => {
		if (!user) return null;
		const unsafeBio = user.unsafeMetadata?.bio;

		return {
			...user,
			bio: typeof unsafeBio === 'string' ? unsafeBio : '',
		};
	}, [user]);

	return (
		<UserContext.Provider value={{ user: appUser }}>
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
