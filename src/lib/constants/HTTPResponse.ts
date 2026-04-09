export const HTTPStatusCode = {
	OK: 200,
	BAD_REQUEST: 400,
	UNAUTHORIZED: 401,
	FORBIDDEN: 403,
	NOT_FOUND: 404,
	CONFLICT: 409,
	GONE: 410,
	UNPROCESSABLE_ENTITY: 422,
	TOO_MANY_REQUESTS: 429,
	INTERNAL_SERVER_ERROR: 500,
	SERVICE_UNAVAILABLE: 503,
};

export const ResponseText = {
	// API Response.
	InvalidAPIRequest: `Invalid API request.`,

	// System Response.
	Invalid: (variable: string) => {
		return `${variable} is invalid.`;
	},
	InvalidDeduction: (
		variable: string,
		min: number,
		currentNumber: number,
		inputNumber: number
	) => {
		return `Invalid deduction for ${variable} (Min is ${min}, but given input was ${inputNumber}, while current is ${currentNumber}).`;
	},
	InvalidType: (variable: string, ...allowTypes: string[]) => {
		let errorMessage = `Invalid type of ${variable}`;
		if (allowTypes) {
			errorMessage += ` (Only accept(s) ${allowTypes.join(', ')})`;
		}
		errorMessage += '.';

		return errorMessage;
	},
	InvalidPageNumber: (page: number) => {
		return `Invalid page number ${page}.`;
	},
	Min: (variable: string, min: number) => {
		return `${variable} cannot be less than ${min}.`;
	},
	MinOrEqual: (variable: string, min: number) => {
		return `${variable} cannot be less than or equal to ${min}.`;
	},
	Max: (variable: string, max: number) => {
		return `${variable} cannot be more than ${max}.`;
	},
	MaxOrEqual: (variable: string, max: number) => {
		return `${variable} cannot be more than or equal to ${max}.`;
	},
	MinLength: (variable: string, minLength: number) => {
		return `${variable} cannot be less than ${minLength} characters.`;
	},
	MaxLength: (variable: string, maxLength: number) => {
		return `${variable} cannot be more than ${maxLength} characters.`;
	},
	DecimalNotAllowed: (variable: string) => {
		return `${variable} does not allow decimal.`;
	},
	OutOfRange: (variable: string, from: number, to: number) => {
		return `Invalid range of ${variable} (Only accept from ${from} to ${to}).`;
	},
	AlreadyExists: (variable: string) => {
		return `${variable} is already exists.`;
	},
	NotExists: (variable: string) => {
		return `${variable} does not exists.`;
	},
	NotMatch: (variable: string) => {
		return `${variable} does not match.`;
	},
	NotFound: (variable: string) => {
		return `${variable} is not found.`;
	},
	Required: (variable: string) => {
		return `${variable} is required.`;
	},
	TooWeak: (variable: string) => {
		return `${variable} is too weak.`;
	},
	CannotBeEmpty: (variable: string) => {
		return `${variable} cannot be empty.`;
	},
	BadRequest: `Bad Request.`,
	NoPermission: `You do not have permission to access this resource.`,
	Unauthorized: `Unauthorized.`,
	InvalidEmailOrPassword: `Invalid email or password.`,
	DataIsMissing: `Data is missing.`,
	SelfActionNotAllowed: `You cannot perform this action on yourself.`,

	// Custom
	SomethingWentWrong: `Something went wrong... Please try again or contact website owner for more informations.`,
};
