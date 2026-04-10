class Constants extends null {
	static readonly ONLINE_THRESHOLD = 3 * 60 * 1000; // 3 minutes in milliseconds
	static readonly MAX_MESSAGE_LENGTH = 2000; // Maximum allowed message length

	/** How long the phone rings before auto-miss (ms). */
	static readonly CALL_RINGING_TIMEOUT_MS = 2 * 60 * 1000; // 2 minutes

	/** Duration of "stop calling me" cooldown (ms). */
	static readonly CALL_COOLDOWN_MS = 5 * 60 * 1000; // 5 minutes
}

export default Constants;
