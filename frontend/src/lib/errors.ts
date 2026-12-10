/** The message to show for a failed request. API errors carry a message written for people. */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong.'
}
