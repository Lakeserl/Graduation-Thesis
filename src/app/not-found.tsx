import Link from 'next/link';

export default function NotFound() {
	return (
		<div className="flex min-h-screen flex-col items-center justify-center bg-gray-50 px-4 text-center dark:bg-gray-900">
			<h1 className="text-9xl font-bold text-gray-900 dark:text-white">404</h1>
			<h2 className="mt-4 text-3xl font-bold tracking-tight text-gray-900 sm:text-4xl dark:text-white">
				Page Not Found
			</h2>
			<p className="mt-4 text-lg text-gray-600 dark:text-gray-400">
				Sorry, we couldn&apos;t find the page you&apos;re looking for.
			</p>
			<div className="mt-8">
				<Link
					href="/"
					className="rounded-md bg-blue-600 px-6 py-3 text-base font-medium text-white shadow-sm hover:bg-blue-700 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:ring-offset-2"
				>
					Go back home
				</Link>
			</div>
		</div>
	);
}
