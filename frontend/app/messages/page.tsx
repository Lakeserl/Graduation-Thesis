'use client';

import { useAuth } from '@/lib/auth-context';

export default function MessagesIndexPage() {
	const { user } = useAuth();

	if (!user) return null;

	return (
		<div className="flex items-center justify-center glass rounded-2xl sm:rounded-3xl shadow-xl p-6 sm:p-8 h-full animate-slide-up animate-delay-200">
			<div className="text-center max-w-md">
				<div className="w-24 h-24 sm:w-32 sm:h-32 bg-indigo-100 rounded-full flex items-center justify-center mx-auto mb-4 sm:mb-6 animate-bounce">
					<span className="text-5xl sm:text-6xl">🤟</span>
				</div>
				<h2 className="text-2xl sm:text-3xl font-bold text-gray-800 mb-3 sm:mb-4">
					Welcome back, {user.username}!
				</h2>
				<p className="text-gray-600 text-base sm:text-lg mb-6 sm:mb-8 px-4">
					Select a conversation from the list to start chatting or video calling
					with sign language support.
				</p>
				<div className="grid grid-cols-2 gap-3 sm:gap-4">
					<div className="p-3 sm:p-4 bg-white/50 rounded-xl">
						<div className="text-xl sm:text-2xl mb-1 sm:mb-2">📹</div>
						<div className="font-semibold text-sm sm:text-base text-gray-800">
							Video Call
						</div>
					</div>
					<div className="p-3 sm:p-4 bg-white/50 rounded-xl">
						<div className="text-xl sm:text-2xl mb-1 sm:mb-2">🤖</div>
						<div className="font-semibold text-sm sm:text-base text-gray-800">
							AI Translation
						</div>
					</div>
				</div>
			</div>
		</div>
	);
}
