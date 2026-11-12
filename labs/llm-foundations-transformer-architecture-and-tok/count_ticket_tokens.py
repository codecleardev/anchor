# Sample — run it (pip install tiktoken) to print YOUR counts for the ticket's segments; the numbers are not predicted here
import tiktoken

enc = tiktoken.get_encoding("cl100k_base")  # the GPT-3.5/GPT-4-era vocabulary
ticket = "Order 48213: charged $1,249.99 twice. 请尽快退款。"
segments = ["Order", " 48213", " $1,249.99", " twice.", " 请尽快退款。"]

for seg in segments:
    ids = enc.encode(seg)
    # decode each id back so you can SEE where the cuts fall (partial-byte CJK pieces show as the replacement character)
    pieces = [enc.decode([i]) for i in ids]
    print(f"{seg!r}: {len(seg)} chars -> {len(ids)} tokens {pieces}")

print(f"whole ticket: {len(ticket)} chars -> {len(enc.encode(ticket))} tokens")

# Newer OpenAI models (gpt-4o, gpt-4.1, gpt-5, o-series) use o200k_base. Compare:
newer = tiktoken.get_encoding("o200k_base")
print(f"whole ticket, o200k_base: {len(newer.encode(ticket))} tokens")
