/**
 * Application route constants
 * Centralized location for all navigation routes to maintain consistency
 */

// Public routes
export const ROUTES = {
	HOME: '/messages',
	LOGIN: '/sign-in',
	REGISTER: '/sign-up',
	NOT_FOUND: '/404',
} as const;

// Protected routes
export const PROTECTED_ROUTES = {
	MESSAGES: '/messages',
	PROFILE: '/profile',
} as const;

// Dynamic route generators
export const getDynamicRoute = {
	userMessages: (userId: string) => `${PROTECTED_ROUTES.MESSAGES}/${userId}`,
} as const;

// Hash/anchor routes
export const HASH_ROUTES = {
	FEATURES: '#features',
} as const;

// Export combined routes object
export const ALL_ROUTES = {
	...ROUTES,
	...PROTECTED_ROUTES,
	...HASH_ROUTES,
	dynamic: getDynamicRoute,
} as const;

// Type exports
export type RouteKey = keyof typeof ROUTES | keyof typeof PROTECTED_ROUTES;
