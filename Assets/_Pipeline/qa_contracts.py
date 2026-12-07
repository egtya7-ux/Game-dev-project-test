"""Shared regex contracts for visual QA and preview curation."""

import re

PROMO_AD_PAT = re.compile(r"(coupon|promo|banner|advert|discount|sale|sponsor)", re.I)

_RAW_TEXTURE_PAT = re.compile(
    r"(normal|nrm|rough|metal|metallic|ao|ambient|height|disp|displacement|spec|specular|bump|opacity|alpha|mask|uv[_-]|albedo|diffuse|basecolor|emissive|orm|packed)",
    re.I,
)
