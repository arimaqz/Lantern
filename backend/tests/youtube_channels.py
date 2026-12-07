"""Known cybersecurity YouTube channels for live feed checks (not fixtures)."""

from __future__ import annotations

from dataclasses import dataclass

from lantern.domain.youtube import feed_url


@dataclass(frozen=True, slots=True)
class YoutubeLiveChannel:
    name: str
    channel_id: str

    @property
    def page_url(self) -> str:
        return f"https://www.youtube.com/channel/{self.channel_id}"

    @property
    def feed_url(self) -> str:
        return feed_url(self.channel_id)


YOUTUBE_LIVE_CHANNELS: tuple[YoutubeLiveChannel, ...] = (
    YoutubeLiveChannel("LiveOverflow", "UClcE-kVhqyiHCcjYwcpfj9w"),
    YoutubeLiveChannel("John Hammond", "UCVeW9qkBjo3zosnqUbG7CFw"),
)
