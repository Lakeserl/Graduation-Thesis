'use client';

import Link from 'next/link';
import { useAuth } from '@/lib/auth-context';
import { PROTECTED_ROUTES, ROUTES, HASH_ROUTES } from '@/lib/constants/routes';

export default function Home() {
	const { user } = useAuth();

	return (
		<div className="min-h-screen bg-linear-to-br from-indigo-500 via-purple-500 to-pink-500 animate-gradient bg-[length:400%_400%]">
			{/* Navigation */}
			<nav className="fixed w-full z-50 glass shadow-sm transition-all duration-300">
				<div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-3 sm:py-4 flex items-center justify-between">
					<h1 className="text-xl sm:text-2xl font-bold bg-clip-text text-transparent bg-linear-to-r from-indigo-600 to-purple-600">
						VietSign Connect
					</h1>
					<div className="flex gap-2 sm:gap-4">
						{user ? (
							<Link
								href={PROTECTED_ROUTES.MESSAGES}
								className="px-4 sm:px-6 py-2 text-sm sm:text-base bg-linear-to-r from-indigo-600 to-purple-600 text-white rounded-full hover:shadow-lg hover:scale-105 transition font-medium"
							>
								Go to Messages
							</Link>
						) : (
							<>
								<Link
									href={ROUTES.LOGIN}
									className="px-4 sm:px-6 py-2 text-sm sm:text-base text-indigo-600 hover:bg-indigo-50 rounded-full transition font-medium"
								>
									Login
								</Link>
								<Link
									href={ROUTES.REGISTER}
									className="px-4 sm:px-6 py-2 text-sm sm:text-base bg-linear-to-r from-indigo-600 to-purple-600 text-white rounded-full hover:shadow-lg hover:scale-105 transition font-medium"
								>
									Sign Up
								</Link>
							</>
						)}
					</div>
				</div>
			</nav>

			{/* Hero Section */}
			<div className="relative pt-24 sm:pt-32 pb-12 sm:pb-20 px-4 sm:px-6 overflow-hidden">
				<div className="max-w-7xl mx-auto text-center relative z-10">
					<div className="animate-fade-in">
						<h1 className="text-4xl sm:text-5xl md:text-6xl lg:text-7xl font-bold text-white mb-4 sm:mb-6 drop-shadow-lg px-2">
							Connect Through <br className="hidden sm:block" />
							<span className="text-transparent bg-clip-text bg-linear-to-r from-yellow-200 to-pink-200">
								Sign Language
							</span>
						</h1>
						<p className="text-base sm:text-xl md:text-2xl text-indigo-100 mb-8 sm:mb-10 max-w-3xl mx-auto leading-relaxed drop-shadow-md px-4">
							VietSign Connect brings the deaf community together with
							AI-powered video calling and real-time sign language recognition.
						</p>
						<div className="flex flex-col sm:flex-row gap-3 sm:gap-4 justify-center animate-slide-up animate-delay-200 px-4">
							{user ? (
								<Link
									href={PROTECTED_ROUTES.MESSAGES}
									className="px-6 sm:px-8 py-3 sm:py-4 bg-white text-indigo-600 rounded-full text-base sm:text-lg font-bold hover:bg-indigo-50 transition shadow-xl hover:scale-105 active:scale-95"
								>
									Go to Messages
								</Link>
							) : (
								<Link
									href={ROUTES.REGISTER}
									className="px-6 sm:px-8 py-3 sm:py-4 bg-white text-indigo-600 rounded-full text-base sm:text-lg font-bold hover:bg-indigo-50 transition shadow-xl hover:scale-105 active:scale-95"
								>
									Get Started Free
								</Link>
							)}
							<Link
								href={HASH_ROUTES.FEATURES}
								className="px-6 sm:px-8 py-3 sm:py-4 glass text-indigo-600 rounded-full text-base sm:text-lg font-bold hover:bg-white/20 transition shadow-xl hover:scale-105 active:scale-95"
							>
								Learn More
							</Link>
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
							title: 'HD Video Calls',
							desc: 'Crystal clear video quality optimized for sign language communication',
						},
						{
							icon: '🤟',
							title: 'AI Sign Language',
							desc: 'Advanced AI recognizes and translates sign language in real-time using MediaPipe',
						},
						{
							icon: '💬',
							title: 'Instant Messaging',
							desc: 'Send text, images, and videos to stay connected with friends',
						},
						{
							icon: '🔒',
							title: 'Secure & Private',
							desc: 'End-to-end encryption ensures your conversations stay private',
						},
						{
							icon: '⚡',
							title: 'Fast & Reliable',
							desc: 'Low latency connections powered by WebSocket technology',
						},
						{
							icon: '🌐',
							title: 'Always Available',
							desc: 'Access from anywhere on any device with internet connection',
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
							Ready to Connect?
						</h2>
						<p className="text-base sm:text-xl text-gray-700 mb-6 sm:mb-8 max-w-2xl mx-auto">
							Join VietSign Connect today and experience the future of deaf
							communication. It&apos;s free, secure, and easy to use.
						</p>
						{user ? (
							<Link
								href={PROTECTED_ROUTES.MESSAGES}
								className="inline-block px-8 sm:px-10 py-3 sm:py-4 bg-linear-to-r from-indigo-600 to-purple-600 text-white rounded-full text-base sm:text-lg font-bold hover:shadow-lg hover:scale-105 transition"
							>
								Go to Messages
							</Link>
						) : (
							<Link
								href={ROUTES.REGISTER}
								className="inline-block px-8 sm:px-10 py-3 sm:py-4 bg-linear-to-r from-indigo-600 to-purple-600 text-white rounded-full text-base sm:text-lg font-bold hover:shadow-lg hover:scale-105 transition"
							>
								Create Free Account
							</Link>
						)}
					</div>
				</div>
			</div>

			{/* Footer */}
			<footer className="bg-white/80 backdrop-blur-md py-8 text-center text-gray-600">
				<p>© 2025 VietSign Connect. All rights reserved.</p>
			</footer>
		</div>
	);
}
