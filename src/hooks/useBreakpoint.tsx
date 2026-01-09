'use client';

import { useEffect, useState } from 'react';

const breakpoints = {
	sm: 640,
	md: 768,
	lg: 1024,
	xl: 1280,
};

export function useBreakpoint() {
	const [width, setWidth] = useState<number | null>(null);

	useEffect(() => {
		const handleResize = () => setWidth(window.innerWidth);
		handleResize();
		window.addEventListener('resize', handleResize);
		return () => window.removeEventListener('resize', handleResize);
	}, []);

	return {
		isMobile: width !== null && width < breakpoints.md,
		isTablet:
			width !== null && width >= breakpoints.md && width < breakpoints.lg,
		isDesktop: width !== null && width >= breakpoints.lg,
		width,
	};
}
