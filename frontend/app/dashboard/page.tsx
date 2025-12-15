'use client';

import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

export default function DashboardPage() {
	const router = useRouter();

	useEffect(() => {
		router.replace('/messages');
	}, [router]);

	return (
		<div className="min-h-screen flex items-center justify-center bg-linear-to-br from-indigo-500 via-purple-500 to-pink-500">
			<div className="animate-spin rounded-full h-16 w-16 border-t-4 border-b-4 border-white"></div>
		</div>
	);
}
