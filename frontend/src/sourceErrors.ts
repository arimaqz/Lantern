/** Operator guidance for backend safe_error_code values on sources and jobs. */
export function sourceErrorMessage(
  code: string | null | undefined,
  adapter?: string,
): string {
  if (!code) return "";
  if (
    adapter === "rss" &&
    (code === "dependency_unavailable" || code === "upstream_unreachable")
  ) {
    return "Could not connect to this feed. Check the URL and network access from this machine.";
  }
  const messages: Record<string, string> = {
    dependency_unavailable:
      "Could not reach RSSHub. Start it from Settings, then verify this Telegram or X source.",
    upstream_unreachable:
      "Could not connect to this feed. Check the URL and network access from this machine.",
    tls_verification_failed:
      "TLS certificate verification failed when fetching the feed. Update Lantern/Python CA trust or inspect HTTPS interception on this network.",
    rsshub_unreachable:
      "Cannot connect to RSSHub. Open Settings, start RSSHub, then verify the source. On Windows the gateway is often http://127.0.0.1:8120.",
    rsshub_timeout:
      "RSSHub did not respond in time. Check that the social stack is running and not overloaded.",
    rsshub_setup_required:
      "RSSHub gateway key is missing. Start the social stack so .local/social/gateway_key is created, or set LANTERN_RSSHUB_KEY_FILE.",
    rsshub_key_rejected:
      "RSSHub rejected the gateway key (401/403). Restart the social stack to rotate the key file.",
    rsshub_service_unavailable:
      "RSSHub returned 503. The gateway may be starting, misconfigured, or the route failed.",
    rsshub_upstream_unavailable:
      "RSSHub could not produce a feed for this route (upstream error). Check the handle and try again later.",
    telegram_channel_inaccessible:
      "Telegram channel is not reachable via the public preview (wrong username, deleted, private, or restricted). Open the t.me/s/… preview in a browser to confirm.",
    telegram_channel_not_found:
      "Telegram rejected this username. Check spelling and that the channel exists.",
    social_profile_not_found:
      "X profile was not found. Check the @handle spelling.",
    social_profile_suspended:
      "X reports this account is suspended.",
    social_profile_blocked:
      "X blocked access to this profile (rate limits, login wall, or account restrictions).",
    rsshub_http_error:
      "RSSHub returned an unexpected HTTP error.",
    invalid_rsshub_endpoint:
      "LANTERN_RSSHUB_URL must be a loopback gateway root (no path), e.g. http://127.0.0.1:1200.",
    rsshub_redirect_forbidden:
      "RSSHub tried to redirect the request; redirects are blocked for safety.",
    unexpected_content_type:
      "The response was not an RSS or Atom feed.",
    response_too_large:
      "The feed response is larger than Lantern will download, so this source was not updated.",
    upstream_id_reused:
      "This feed reused an entry id for different content, so Lantern kept the previous checkpoint. Collected reports are unchanged.",
    upstream_404: "The feed URL returned 404 Not Found.",
    x_auth_required:
      "X authentication is required. Open Sources → X and configure auth_token.",
    upstream_401: "The feed URL returned 401 Unauthorized.",
    upstream_403:
      "The feed URL returned 403 Forbidden. Some publishers (e.g. Cloudflare-protected WordPress feeds) block automated clients; there is no safe bypass from Lantern.",
    upstream_429: "The feed asked us to slow down (429).",
    youtube_handle_unsupported:
      "Use a channel URL (youtube.com/channel/UC…) or the videos.xml feed URL. @handle links are not supported in this release.",
    youtube_url_unsupported:
      "Paste a channel or feed URL, not a video, playlist, or search link.",
    invalid_youtube_channel:
      "Could not find a valid YouTube channel ID in that URL.",
    invalid_youtube_host: "Only youtube.com channel feed URLs are supported.",
    empty_youtube_feed: "The channel feed had no video entries.",
    upstream_503: "The feed server returned 503 Service Unavailable.",
    fetch_timeout: "Fetching the feed timed out.",
    invalid_xml: "The feed XML could not be parsed.",
    social_original_url_required:
      "RSSHub returned items without valid Telegram/X original URLs.",
  };
  if (code === "unexpected_content_type" && adapter && adapter !== "rss") {
    return "RSSHub responded, but the body was not an RSS or Atom feed.";
  }
  if (messages[code]) return messages[code];
  if (code === "rsshub_http_502") {
    return "RSSHub could not build this feed (often wrong handle, private/banned Telegram channel, or X profile issue). Verify the source again for a specific reason, or check the public preview in a browser.";
  }
  if (code.startsWith("rsshub_http_")) {
    return `RSSHub returned HTTP ${code.slice("rsshub_http_".length)}. Verify the source again for details.`;
  }
  const upstreamStatus = /^upstream_(\d{3})$/.exec(code);
  if (upstreamStatus) {
    return `The feed URL returned HTTP ${upstreamStatus[1]}.`;
  }
  return code.replaceAll("_", " ");
}
