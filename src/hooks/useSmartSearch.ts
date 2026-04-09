'use client';

import { useEffect, useRef, useState } from 'react';

export interface UseSmartSearchOptions<T> {
	/** Controlled search query from the parent */
	query: string;
	/** Milliseconds to wait after typing stops before fetching. Default: 700 */
	debounceMs?: number;
	/**
	 * Synchronously filter items from local cache.
	 * Called on every keystroke for instant, zero-latency results.
	 */
	cacheFilter: (query: string) => T[];
	/**
	 * Async function to fetch results from the backend.
	 * Called after the debounce delay.
	 * Should cache any new entities (e.g. users) internally via Redux dispatch.
	 * Its return value replaces the cache results.
	 */
	fetchFn: (query: string) => Promise<T[]>;
}

export interface UseSmartSearchResult<T> {
	results: T[];
	isFetching: boolean;
}

/**
 * Generic debounced cache-first search hook.
 *
 * Behaviour:
 * 1. On every `query` change: instantly filters via `cacheFilter` (zero latency).
 * 2. After `debounceMs` of inactivity: calls `fetchFn` for fresh server results,
 *    which then replace the cache results.
 * 3. When `query` is empty: returns an empty array.
 *
 * Suitable for searching conversations, users, or any cached list.
 * The `fetchFn` is responsible for persisting new entities to Redux so future
 * cache filters can find them.
 */
export function useSmartSearch<T>({
	query,
	debounceMs = 700,
	cacheFilter,
	fetchFn,
}: UseSmartSearchOptions<T>): UseSmartSearchResult<T> {
	const [results, setResults] = useState<T[]>([]);
	const [isFetching, setIsFetching] = useState(false);

	// Always-fresh refs so the effect closure never becomes stale
	const cacheFilterRef = useRef(cacheFilter);
	cacheFilterRef.current = cacheFilter;
	const fetchFnRef = useRef(fetchFn);
	fetchFnRef.current = fetchFn;

	useEffect(() => {
		const trimmed = query.trim();

		if (!trimmed) {
			setResults([]);
			setIsFetching(false);
			return;
		}

		// Instant cache results on every keystroke
		setResults(cacheFilterRef.current(trimmed));

		// Debounced backend fetch
		let cancelled = false;

		const timer = setTimeout(async () => {
			setIsFetching(true);
			try {
				const fetched = await fetchFnRef.current(trimmed);
				if (!cancelled) setResults(fetched);
			} catch (err) {
				console.error('[useSmartSearch] fetch error:', err);
			} finally {
				if (!cancelled) setIsFetching(false);
			}
		}, debounceMs);

		return () => {
			cancelled = true;
			clearTimeout(timer);
		};
	}, [query, debounceMs]);

	return { results, isFetching };
}
