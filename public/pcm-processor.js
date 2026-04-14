/**
 * AudioWorklet processor — converts Float32 audio frames to Int16 PCM buffers
 * and posts them back to the main thread for forwarding to Deepgram.
 *
 * Replaces the deprecated ScriptProcessorNode / onaudioprocess approach.
 * Runs on the dedicated audio rendering thread, off the main thread.
 */
class PCMProcessor extends AudioWorkletProcessor {
	/**
	 * @param {Float32Array[][]} inputs  - Channel data from connected source nodes.
	 * @returns {boolean} Return true to keep the processor alive.
	 */
	process(inputs) {
		const input = inputs[0];
		if (!input || !input[0] || input[0].length === 0) return true;

		const float32 = input[0];
		const int16 = new Int16Array(float32.length);
		for (let i = 0; i < float32.length; i++) {
			const clamped = Math.max(-1, Math.min(1, float32[i]));
			int16[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
		}

		// Transfer the buffer (zero-copy) to the main thread.
		this.port.postMessage(int16.buffer, [int16.buffer]);
		return true;
	}
}

registerProcessor('pcm-processor', PCMProcessor);
