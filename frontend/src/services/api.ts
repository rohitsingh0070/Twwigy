import type {
  ApiTokenMetadata,
  CartResponse,
  ChatResponse,
  CreatedApiTokenResponse,
  DietType,
  OrderPreviewResponse,
  OrderResponse,
  RestaurantMenuResponse,
  RestaurantSearchResponse,
  UserMe,
  UserProfile,
} from "../types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

async function request<T>(
  path: string,
  token: string | null,
  init: RequestInit = {}
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(apiUrl(path), {
    ...init,
    headers,
    credentials: "include",
  });

  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      detail = body.detail || body.message || detail;
    } catch {
      // ignore non-JSON body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  createEvalToken(payload: {
    diet: DietType;
    allergens: string[];
    city: string;
    budget?: number;
    name?: string;
    address?: string;
  }): Promise<{ token: string }> {
    return request("/api/eval/token", null, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  googleSignIn(id_token: string): Promise<{ user: UserMe; token: string }> {
    return request("/api/auth/google", null, {
      method: "POST",
      body: JSON.stringify({ id_token }),
    });
  },

  registerAccount(payload: {
    name: string;
    email: string;
    password: string;
    confirm_password: string;
  }): Promise<{ user: UserMe; token: string }> {
    return request("/api/auth/register", null, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  loginAccount(email: string, password: string): Promise<{ user: UserMe; token: string }> {
    return request("/api/auth/login", null, {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
  },

  logout(): Promise<{ status: string }> {
    return request("/api/auth/logout", null, { method: "POST" });
  },

  getMe(token: string): Promise<UserMe> {
    return request("/api/users/me", token);
  },

  updateProfile(
    token: string,
    payload: Partial<UserProfile>
  ): Promise<UserProfile> {
    return request("/api/users/profile", token, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
  },

  searchRestaurants(params: Record<string, string | number | boolean | undefined>): Promise<RestaurantSearchResponse> {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "") qs.set(k, String(v));
    });
    return request(`/api/restaurants?${qs.toString()}`, null);
  },

  getMenu(restaurantId: string): Promise<RestaurantMenuResponse> {
    return request(`/api/restaurants/${encodeURIComponent(restaurantId)}/menu`, null);
  },

  getCart(token: string): Promise<CartResponse> {
    return request("/api/cart", token);
  },

  addToCart(token: string, dish_id: string, quantity = 1): Promise<CartResponse> {
    return request("/api/cart/items", token, {
      method: "POST",
      body: JSON.stringify({ dish_id, quantity }),
    });
  },

  updateCartItem(token: string, itemId: string, quantity: number): Promise<CartResponse> {
    return request(`/api/cart/items/${encodeURIComponent(itemId)}`, token, {
      method: "PATCH",
      body: JSON.stringify({ quantity }),
    });
  },

  removeCartItem(token: string, itemId: string): Promise<CartResponse> {
    return request(`/api/cart/items/${encodeURIComponent(itemId)}`, token, {
      method: "DELETE",
    });
  },

  previewOrder(token: string): Promise<OrderPreviewResponse> {
    return request("/api/orders/preview", token, {
      method: "POST",
      body: JSON.stringify({}),
    });
  },

  placeOrder(
    token: string,
    confirmation_id: string,
    high_value_confirmed = false
  ): Promise<OrderResponse> {
    return request("/api/orders", token, {
      method: "POST",
      body: JSON.stringify({ confirmation_id, high_value_confirmed }),
    });
  },

  listOrders(token: string): Promise<OrderResponse[]> {
    return request("/api/orders", token);
  },

  trackOrder(token: string, orderId: string): Promise<OrderResponse> {
    return request(`/api/orders/${encodeURIComponent(orderId)}`, token);
  },

  cancelOrder(token: string, orderId: string, reason?: string): Promise<OrderResponse> {
    return request(`/api/orders/${encodeURIComponent(orderId)}/cancel`, token, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
  },

  sendChat(
    token: string,
    message: string,
    conversation_id?: string | null
  ): Promise<ChatResponse> {
    return request("/api/chat", token, {
      method: "POST",
      body: JSON.stringify({ message, conversation_id: conversation_id || undefined }),
    });
  },

  async transcribeAudio(
    token: string,
    audioBlob: Blob
  ): Promise<{ text: string; language: string; provider: string }> {
    const form = new FormData();
    const ext = audioBlob.type.includes("wav") ? "wav" : audioBlob.type.includes("ogg") ? "ogg" : "webm";
    form.append("audio", audioBlob, `voice.${ext}`);

    const res = await fetch(apiUrl("/api/voice/transcribe"), {
      method: "POST",
      headers: { Authorization: `Bearer ${token}` },
      body: form,
      credentials: "include",
    });
    if (!res.ok) {
      let detail = `Transcription failed (${res.status})`;
      try {
        const body = await res.json();
        detail = body.detail || detail;
      } catch {
        // ignore non-JSON
      }
      throw new Error(detail);
    }
    return res.json();
  },

  async speakText(token: string, text: string, language = "en"): Promise<Blob> {
    const res = await fetch(apiUrl("/api/voice/speak"), {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ text, language }),
      credentials: "include",
    });
    if (!res.ok) {
      throw new Error(`TTS failed (${res.status})`);
    }
    return res.blob();
  },

  createToken(
    token: string,
    payload: { label: string; expires_in_days: number | null }
  ): Promise<CreatedApiTokenResponse> {
    return request("/api/tokens", token, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  },

  listTokens(token: string): Promise<ApiTokenMetadata[]> {
    return request("/api/tokens", token);
  },

  getToken(token: string, tokenId: string): Promise<ApiTokenMetadata> {
    return request(`/api/tokens/${encodeURIComponent(tokenId)}`, token);
  },

  revokeToken(token: string, tokenId: string): Promise<ApiTokenMetadata> {
    return request(`/api/tokens/${encodeURIComponent(tokenId)}`, token, {
      method: "DELETE",
    });
  },
};
