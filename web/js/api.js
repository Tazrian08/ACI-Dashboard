export class ApiError extends Error {
  constructor(message, status, payload = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.payload = payload;
  }
}

export async function apiFetch(path, options = {}) {
  const { method = 'GET', body, isFormData = false } = options;
  const headers = {};
  let reqBody;

  if (isFormData) {
    reqBody = body;
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    reqBody = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: reqBody,
      credentials: 'same-origin',
    });
  } catch (_err) {
    throw new ApiError('Unable to reach the server. Please check your connection and try again.', 0);
  }

  const contentType = response.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await response.json() : null;

  if (!response.ok) {
    let message = 'Request failed.';
    if (data && typeof data.detail === 'string') {
      message = data.detail;
    } else if (data && Array.isArray(data.detail) && data.detail.length > 0) {
      message = data.detail.map((d) => d.msg || String(d)).join('; ');
    }
    throw new ApiError(message, response.status, data);
  }

  return data;
}
