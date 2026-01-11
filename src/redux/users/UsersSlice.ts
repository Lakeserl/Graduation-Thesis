import { createSlice, PayloadAction } from '@reduxjs/toolkit';

export type UserData = {
	userId: string;
	firstName: string;
	lastName: string;
	avatar: string | null;
	bio: string | null;
};

interface UsersState {
	value: Record<string, UserData>;
}

/**
 * This will protect against unwanted fields in the conversation payload
 */
const userMapper = (payload: UserData): UserData => {
	return {
		userId: payload.userId,
		firstName: payload.firstName,
		lastName: payload.lastName,
		avatar: payload.avatar,
		bio: payload.bio,
	};
};

const usersSlice = createSlice({
	name: 'users',
	initialState: {
		value: {},
	} as UsersState,
	reducers: {
		// Add or update a single user
		setUser: (state, action: PayloadAction<UserData>) => {
			const mapped = userMapper(action.payload);
			state.value[mapped.userId] = mapped;
		},

		// Add or update multiple users
		setUsers: (state, action: PayloadAction<UserData[]>) => {
			action.payload.forEach((user) => {
				const mappedUser = userMapper(user);
				state.value[mappedUser.userId] = mappedUser;
			});
		},

		// Remove a user from cache
		removeUser: (state, action: PayloadAction<string>) => {
			delete state.value[action.payload];
		},

		// Clear all users (e.g., on logout)
		UsersDispose: (state) => {
			state.value = {};
		},
	},
});

export const usersActions = usersSlice.actions;
export const usersReducer = usersSlice.reducer;
