'use client';

import { MessageBoxBackground } from '@/components/ui/features/MessageBoxBackground';
import { useClerkUser } from '@/components/context/ClerkUserContext';

export default function MessagesPage() {
	const { user } = useClerkUser();

	return (
		<MessageBoxBackground>
			<div className="text-center max-w-md">
				<div className="w-24 h-24 sm:w-32 sm:h-32 bg-indigo-100 rounded-full flex items-center justify-center mx-auto mb-4 sm:mb-6 animate-bounce">
					<span className="text-5xl sm:text-6xl">🤟</span>
				</div>
				<h2 className="text-2xl sm:text-3xl font-bold text-gray-800 mb-3 sm:mb-4">
					Chào mừng, {user?.firstName ?? 'User'}!
				</h2>
				<p className="text-gray-600 text-base sm:text-lg mb-6 sm:mb-8 px-4">
					Chọn một cuộc trò chuyện từ danh sách để bắt đầu nhắn tin hoặc gọi
					video với hỗ trợ ngôn ngữ ký hiệu.
				</p>
				<div className="grid grid-cols-2 gap-3 sm:gap-4">
					<div className="p-3 sm:p-4 bg-white/50 rounded-xl">
						<div className="text-xl sm:text-2xl mb-1 sm:mb-2">📹</div>
						<div className="font-semibold text-sm sm:text-base text-gray-800">
							Gọi video
						</div>
					</div>
					<div className="p-3 sm:p-4 bg-white/50 rounded-xl">
						<div className="text-xl sm:text-2xl mb-1 sm:mb-2">🤖</div>
						<div className="font-semibold text-sm sm:text-base text-gray-800">
							Dịch AI
						</div>
					</div>
				</div>
			</div>
		</MessageBoxBackground>
	);
}
