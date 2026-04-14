'use client';

import { useUser } from '@clerk/nextjs';
import { createContext, useContext, useMemo } from 'react';
import { UserArea } from '../../../.prisma/generated';

type AppUserContextValue = {
	user:
		| ({
				bio?: string;
				area?: UserArea;
		  } & ReturnType<typeof useUser>['user'])
		| null;
};

const UserContext = createContext<AppUserContextValue | null>(null);

export function ClerkUserProvider({ children }: { children: React.ReactNode }) {
	const { user } = useUser();

	const appUser = useMemo(() => {
		if (!user) return null;
		const unsafeBio = user.unsafeMetadata?.bio;
		const publicArea = user.publicMetadata?.area;

		return {
			...user,
			bio: typeof unsafeBio === 'string' ? unsafeBio : '',
			area: publicArea as UserArea | undefined,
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
