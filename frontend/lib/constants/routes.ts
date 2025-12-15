/**
 * Application route constants
 * Centralized location for all navigation routes to maintain consistency
 */

// Public routes
export const ROUTES = {
	HOME: '/',
	LOGIN: '/login',
	REGISTER: '/register',
	NOT_FOUND: '/404',
} as const;

// Protected routes
export const PROTECTED_ROUTES = {
	MESSAGES: '/messages',
	DASHBOARD: '/dashboard',
	PROFILE: '/profile',
} as const;

// API routes
export const API_ROUTES = {
	AUTH: {
		LOGIN: '/api/auth/login',
		REGISTER: '/api/auth/register',
		LOGOUT: '/api/auth/logout',
		SESSION: '/api/auth/session',
	},
	USERS: {
		BASE: '/api/users',
		BY_ID: (userId: string) => `/api/users/${userId}`,
		SEARCH: '/api/users/search',
	},
	FRIENDS: {
		BASE: '/api/friends',
		REQUESTS: '/api/friends/requests',
		REQUEST: '/api/friends/request',
		ACCEPT: '/api/friends/accept',
		REJECT: '/api/friends/reject',
		BLOCK: '/api/friends/block',
	},
	MESSAGES: {
		BY_USER: (userId: string) => `/api/messages/${userId}`,
	},
	PROFILE: '/api/profile',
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
	API: API_ROUTES,
	dynamic: getDynamicRoute,
} as const;

// Type exports
export type RouteKey = keyof typeof ROUTES | keyof typeof PROTECTED_ROUTES;
export type ApiRouteKey = keyof typeof API_ROUTES;
