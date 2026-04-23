'use client';

import { AuthConditionalButton } from '@/components/auth/AuthConditionalButton';
import { LinearPurpleBackground } from '@/components/layouts/LinearPurpleBackground';
import { Button } from '@/components/ui/atoms/Button';
import { HASH_ROUTES, ROUTES } from '@/lib/constants';

export default function Home() {
	return (
		<LinearPurpleBackground>
			{/* Navigation */}
			<nav className="fixed w-full z-50 glass shadow-sm transition-all duration-300">
				<div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-3 sm:py-4 flex items-center justify-between">
					<h1 className="text-xl sm:text-2xl font-bold bg-clip-text text-transparent bg-linear-to-r from-indigo-600 to-purple-600">
						Sign Connect
					</h1>
					<div className="flex gap-2 sm:gap-4">
						<AuthConditionalButton
							size="sm"
							authenticatedText=""
							unauthenticatedText="Đăng Nhập"
							unauthenticatedHref={ROUTES.LOGIN}
						/>
						<AuthConditionalButton
							size="sm"
							authenticatedText="Đến Tin Nhắn"
							unauthenticatedText="Đăng Ký"
						/>
					</div>
				</div>
			</nav>

			{/* Hero Section */}
			<div className="relative pt-24 sm:pt-32 pb-12 sm:pb-20 px-4 sm:px-6 overflow-hidden">
				<div className="max-w-7xl mx-auto text-center relative z-10">
					<div className="animate-fade-in">
						<h1 className="text-4xl sm:text-5xl md:text-6xl lg:text-7xl font-bold text-white mb-4 sm:mb-6 drop-shadow-lg px-2">
							Kết Nối Qua <br className="hidden sm:block" />
							<span className="text-transparent bg-clip-text bg-linear-to-r from-yellow-200 to-pink-200">
								Ngôn Ngữ Ký Hiệu
							</span>
						</h1>
						<p className="text-base sm:text-xl md:text-2xl text-indigo-100 mb-8 sm:mb-10 max-w-3xl mx-auto leading-relaxed drop-shadow-md px-4">
							Sign Connect kết nối cộng đồng người khiếm thính với cuộc gọi
							video được hỗ trợ bởi AI và nhận diện ngôn ngữ ký hiệu theo thời
							gian thực.
						</p>
						<div className="flex flex-col sm:flex-row gap-3 sm:gap-4 justify-center animate-slide-up animate-delay-200 px-4">
							<AuthConditionalButton
								variant="secondary"
								size="md"
								authenticatedText="Đến Tin Nhắn"
								unauthenticatedText="Bắt Đầu Miễn Phí"
							/>
							<Button
								variant="secondary"
								size="md"
								href={HASH_ROUTES.FEATURES}
								className="glass"
							>
								Tìm Hiểu Thêm
							</Button>
						</div>
					</div>
				</div>

				{/* Decorative blobs - hidden on mobile */}
				<div className="hidden md:block absolute top-1/4 left-10 w-72 h-72 bg-purple-400 rounded-full mix-blend-multiply filter blur-xl opacity-70 animate-blob"></div>
				<div className="hidden md:block absolute top-1/3 right-10 w-72 h-72 bg-yellow-400 rounded-full mix-blend-multiply filter blur-xl opacity-70 animate-blob animation-delay-2000"></div>
				<div className="hidden md:block absolute -bottom-8 left-1/2 w-72 h-72 bg-pink-400 rounded-full mix-blend-multiply filter blur-xl opacity-70 animate-blob animation-delay-4000"></div>
			</div>

			{/* Features Grid */}
			<div
				id="features"
				className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12 sm:py-16 lg:py-20"
			>
				<div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-6 lg:gap-8">
					{[
						{
							icon: '📹',
							title: 'Gọi Video HD',
							desc: 'Chất lượng video sắc nét được tối ưu hóa cho giao tiếp ngôn ngữ ký hiệu',
						},
						{
							icon: '🤟',
							title: 'AI Ngôn Ngữ Ký Hiệu',
							desc: 'AI tiên tiến nhận diện và dịch ngôn ngữ ký hiệu theo thời gian thực bằng MediaPipe',
						},
						{
							icon: '💬',
							title: 'Nhắn Tin Tức Thì',
							desc: 'Gửi văn bản, hình ảnh và video để duy trì kết nối với bạn bè',
						},
						{
							icon: '🔒',
							title: 'An Toàn & Riêng Tư',
							desc: 'Mã hóa đầu cuối đảm bảo cuộc trò chuyện của bạn luôn được bảo mật',
						},
						{
							icon: '⚡',
							title: 'Nhanh & Đáng Tin Cậy',
							desc: 'Kết nối độ trễ thấp được hỗ trợ bởi công nghệ WebSocket',
						},
						{
							icon: '🌐',
							title: 'Luôn Sẵn Sàng',
							desc: 'Truy cập từ mọi nơi trên mọi thiết bị có kết nối Internet',
						},
					].map((feature, index) => (
						<div
							key={index}
							className="glass p-6 sm:p-8 rounded-2xl shadow-lg hover:transform hover:-translate-y-2 transition duration-300 animate-slide-up"
							style={{ animationDelay: `${index * 100}ms` }}
						>
							<div className="text-4xl sm:text-5xl mb-4 sm:mb-6 bg-white/50 w-16 h-16 sm:w-20 sm:h-20 rounded-2xl flex items-center justify-center shadow-inner">
								{feature.icon}
							</div>
							<h3 className="text-lg sm:text-xl font-bold mb-2 sm:mb-3 text-gray-800">
								{feature.title}
							</h3>
							<p className="text-sm sm:text-base text-gray-700 leading-relaxed">
								{feature.desc}
							</p>
						</div>
					))}
				</div>
			</div>

			{/* CTA Section */}
			<div className="max-w-5xl mx-auto px-4 sm:px-6 pb-12 sm:pb-20">
				<div className="glass p-8 sm:p-12 rounded-3xl shadow-2xl text-center relative overflow-hidden">
					<div className="relative z-10">
						<h2 className="text-3xl sm:text-4xl font-bold mb-4 sm:mb-6 text-gray-800">
							Sẵn Sàng Kết Nối?
						</h2>
						<p className="text-base sm:text-xl text-gray-700 mb-6 sm:mb-8 max-w-2xl mx-auto">
							Tham gia Sign Connect ngay hôm nay và trải nghiệm tương lai của
							giao tiếp người khiếm thính. Miễn phí, an toàn và dễ sử dụng.
						</p>
						<AuthConditionalButton
							variant="primary"
							size="lg"
							authenticatedText="Đến Tin Nhắn"
							unauthenticatedText="Tạo Tài Khoản Miễn Phí"
						/>
					</div>
				</div>
			</div>

			{/* Footer */}
			<footer className="bg-white/80 backdrop-blur-md py-8 text-center text-gray-600">
				<p>© 2025 Sign Connect. All rights reserved.</p>
			</footer>
		</LinearPurpleBackground>
	);
}
