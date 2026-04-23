export function PageUserNotFound() {
	return (
		<div className="flex flex-col items-center justify-center h-full">
			<div className="w-24 h-24 sm:w-32 sm:h-32 bg-red-100 rounded-full flex items-center justify-center mx-auto mb-4 sm:mb-6 animate-bounce">
				<span className="text-5xl sm:text-6xl">❌</span>
			</div>
			<h2 className="text-2xl sm:text-3xl font-bold text-gray-800 mb-3 sm:mb-4">
				User Not Found
			</h2>
			<p className="text-gray-600 text-base sm:text-lg mb-6 sm:mb-8 px-4 text-center">
				The user you are trying to message does not exist. Please check the
				username and try again.
			</p>
		</div>
	);
}
