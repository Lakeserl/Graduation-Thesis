'use client';

import { createContext, useContext, useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { PROTECTED_ROUTES, ROUTES, API_ROUTES } from '@/lib/constants/routes';

interface User {
	id: string;
	email: string;
	username: string;
	fullName?: string;
	avatar?: string;
	bio?: string;
}

interface AuthContextType {
	user: User | null;
	loading: boolean;
	login: (email: string, password: string) => Promise<void>;
	register: (
		email: string,
		username: string,
		password: string,
		fullName?: string
	) => Promise<void>;
	logout: () => Promise<void>;
	updateUser: (data: Partial<User>) => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
	const [user, setUser] = useState<User | null>(null);
	const [loading, setLoading] = useState(true);
	const [mounted, setMounted] = useState(false);
	const router = useRouter();

	useEffect(() => {
		setMounted(true);
	}, []);

	useEffect(() => {
		if (mounted) {
			checkAuth();
		}
	}, [mounted]);

	const checkAuth = async () => {
		try {
			const res = await fetch('/api/auth/me');
			if (res.ok) {
				const data = await res.json();
				setUser(data.user);
			}
		} catch (error) {
			console.error('Auth check failed:', error);
		} finally {
			setLoading(false);
		}
	};

	const login = async (email: string, password: string) => {
		const res = await fetch('/api/auth/login', {
			method: 'POST',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify({ email, password }),
		});

		if (!res.ok) {
			const error = await res.json();
			throw new Error(error.message || 'Login failed');
		}

		const data = await res.json();
		setUser(data.user);
		router.push(PROTECTED_ROUTES.DASHBOARD);
	};

	const register = async (
		email: string,
		username: string,
		password: string,
		fullName?: string
	) => {
		const res = await fetch(API_ROUTES.AUTH.REGISTER, {
			method: 'POST',
			headers: { 'Content-Type': 'application/json' },
			body: JSON.stringify({ email, username, password, fullName }),
		});

		if (!res.ok) {
			const error = await res.json();
			throw new Error(error.message || 'Registration failed');
		}

		const data = await res.json();
		setUser(data.user);
		router.push(PROTECTED_ROUTES.MESSAGES);
	};

	const logout = async () => {
		await fetch(API_ROUTES.AUTH.LOGOUT, { method: 'POST' });
		setUser(null);
		router.push(ROUTES.LOGIN);
	};

	const updateUser = (data: Partial<User>) => {
		setUser((prev) => (prev ? { ...prev, ...data } : null));
	};

	return (
		<AuthContext.Provider
			value={{ user, loading, login, register, logout, updateUser }}
		>
			{children}
		</AuthContext.Provider>
	);
}

export function useAuth() {
	const context = useContext(AuthContext);
	if (context === undefined) {
		throw new Error('useAuth must be used within an AuthProvider');
	}
	return context;
}
