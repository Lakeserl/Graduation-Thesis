interface ResizeHandleSVGProps extends React.SVGProps<SVGSVGElement> {
	/** Which diagonal direction the lines run — mirrors the resize handle side. */
	direction: 'left' | 'right';
}

export function ResizeHandleSVG({ direction, ...props }: ResizeHandleSVGProps) {
	return (
		<svg viewBox="0 0 20 20" {...props}>
			<path
				d={
					direction === 'left'
						? 'M6 6l8 8M3 6l11 11M0 6l14 14'
						: 'M14 6l-8 8M17 6l-11 11M20 6l-14 14'
				}
				stroke="currentColor"
				strokeWidth="1.5"
				fill="none"
			/>
		</svg>
	);
}
