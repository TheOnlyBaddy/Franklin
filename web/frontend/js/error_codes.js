// Made from bot/utils/error_codes.py. Don't edit it here: run `python bot/utils/error_codes.py`.
export const MESSAGES = {
  "API-200": "Something unexpected went wrong on the server.",
  "API-201": "This could not be found.",
  "API-202": "The request was not valid.",
  "API-203": "Too many tries. Please wait a minute.",
  "API-204": "This address only works on this computer.",
  "API-210": "The data could not be loaded.",
  "API-211": "The database can't be reached right now. Please try again in a few minutes.",
  "API-212": "The database isn't connected yet. Please try again in a minute.",
  "API-213": "The data took too long to load. Please try again.",
  "API-220": "Discord gave an unexpected error.",
  "API-221": "Franklin is not connected on this host right now.",
  "API-230": "The sign-in failed.",
  "API-231": "You are not signed in.",
  "API-232": "This Discord account has no staff role.",
  "API-233": "The sign-in took too long or was opened twice. Please start again.",
  "API-234": "The sign-in was cancelled at Discord.",
  "API-235": "Discord did not answer the sign-in. Please try again.",
  "API-236": "Discord did not confirm the sign-in.",
  "API-237": "Staff sign-in is not set up on this host.",
  "API-238": "This request came from another website.",
  "API-240": "A file could not be read.",
  "API-241": "The log could not be read.",
  "WEB-300": "Something unexpected went wrong on this page.",
  "WEB-301": "This page does not exist.",
  "WEB-302": "A file of this page is missing.",
  "WEB-310": "The server gave an answer that this page can't read.",
  "WEB-311": "The server can't be reached. Check your internet and try again.",
  "WEB-312": "You could not be signed out. Please try again."
};
export const CODES = {
  "WEB_UNKNOWN": "WEB-300",
  "PAGE_NOT_FOUND": "WEB-301",
  "PAGE_FILES_MISSING": "WEB-302",
  "WEB_NETWORK_UNKNOWN": "WEB-310",
  "NO_CONNECTION": "WEB-311",
  "SIGN_OUT_FAILED": "WEB-312"
};
