import { ClerkUserProvider } from '@/context/ClerkUserContext';
import { ToastContainer } from '@/components/ui/display/Toast';
import { ClerkProvider } from '@clerk/nextjs';
import type { Metadata } from 'next';
import { Geist, Geist_Mono } from 'next/font/google';
import Script from 'next/script';
import './globals.css';
import StoreProvider from '../redux/StoreProvider';

const geistSans = Geist({
	variable: '--font-geist-sans',
	subsets: ['latin'],
});

const geistMono = Geist_Mono({
	variable: '--font-geist-mono',
	subsets: ['latin'],
});

export const metadata: Metadata = {
	title: 'Sign Connect - Video Calling for the Deaf',
	description:
		'Connect with the deaf community through video calls and real-time sign language recognition.',
};

export default function RootLayout({
	children,
}: Readonly<{
	children: React.ReactNode;
}>) {
	return (
		<ClerkProvider>
			<ClerkUserProvider>
				<StoreProvider>
					<html lang="en" suppressHydrationWarning>
						<head>
							<Script
								src="https://ajax.googleapis.com/ajax/libs/jquery/3.7.1/jquery.min.js"
								crossOrigin="anonymous"
							></Script>
						</head>
						<body
							className={`${geistSans.variable} ${geistMono.variable} antialiased`}
						>
							{children}
							<ToastContainer />
						</body>
					</html>
				</StoreProvider>
			</ClerkUserProvider>
		</ClerkProvider>
	);
}
