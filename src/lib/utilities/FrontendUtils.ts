/**
 * Represents the parsed metadata for a CALL message type.
 */
export type CallMetadata = {
	startedAt: string;
	endedAt: string | null;
	status:
		| 'CANCELLED'
		| 'MISSED'
		| 'ANSWERED'
		| 'DECLINED'
		| 'COMPLETED'
		| 'FAILED';
};

/**
 * Parses the `metadata` JSON string on a message object and returns it as T.
 * Returns null if metadata is absent, empty, or unparseable.
 */
export function messageMetadataResolvable<T>(message: {
	metadata: string;
}): T | null {
	try {
		if (!message.metadata) return null;
		return JSON.parse(message.metadata) as T;
	} catch {
		return null;
	}
}

export function fullNameParser(
	firstName?: string | null,
	lastName?: string | null
) {
	return `${firstName ?? ''} ${lastName ?? ''}`.trim();
}

/**
 * Optimise Opus codec parameters in the SDP to improve voice quality.
 * – Enables in-band FEC (forward error correction) so minor packet loss
 *   doesn't produce audible artefacts.
 * – Sets a generous bitrate ceiling (128 kbps) for clear audio while
 *   keeping bandwidth reasonable (Discord uses ~64-96 kbps for voice).
 * – Enables DTX (discontinuous transmission) to save bandwidth in silence.
 */
export function optimizeOpusSdp(sdp: string): string {
	const opusMatch = sdp.match(/a=rtpmap:(\d+) opus\/48000/);
	if (!opusMatch) return sdp;

	const pt = opusMatch[1];
	const fmtpRegex = new RegExp(`a=fmtp:${pt} (.+)`);
	const fmtpMatch = sdp.match(fmtpRegex);

	const opusParams: Record<string, string> = {
		maxaveragebitrate: '128000',
		maxplaybackrate: '48000',
		useinbandfec: '1',
		usedtx: '1',
	};

	if (fmtpMatch) {
		// Merge with existing params (browser may already set some)
		const existing = fmtpMatch[1]
			.split(';')
			.reduce<Record<string, string>>((acc, p) => {
				const [k, v] = p.trim().split('=');
				if (k) acc[k] = v;
				return acc;
			}, {});

		Object.assign(existing, opusParams);

		const newFmtp = `a=fmtp:${pt} ${Object.entries(existing)
			.map(([k, v]) => `${k}=${v}`)
			.join('; ')}`;
		return sdp.replace(fmtpRegex, newFmtp);
	}

	// No existing fmtp line for Opus — insert one after the rtpmap line
	const rtpmapLine = `a=rtpmap:${pt} opus/48000/2`;
	const newFmtp = `a=fmtp:${pt} ${Object.entries(opusParams)
		.map(([k, v]) => `${k}=${v}`)
		.join('; ')}`;
	return sdp.replace(rtpmapLine, `${rtpmapLine}\r\n${newFmtp}`);
}

export function audioMediaConfig(deviceId?: string | null) {
	return {
		deviceId: deviceId ? { exact: deviceId } : undefined,
		echoCancellation: true,
		noiseSuppression: true,
		autoGainControl: true,
		sampleRate: 48000,
		channelCount: 1,
	};
}

export function videoMediaConfig(deviceId?: string | null) {
	return {
		deviceId: deviceId ? { exact: deviceId } : undefined,
		width: { ideal: 1280 },
		height: { ideal: 720 },
		frameRate: { ideal: 16, max: 30 },
		facingMode: 'user',
	};
}
