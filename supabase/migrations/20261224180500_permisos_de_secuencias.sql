-- Se crearon antes de que lo nuevo naciera cerrado, y quedaron abiertas a la clave pública.
revoke all on sequence public.document_chunks_id_seq, public.conversation_exchanges_id_seq
  from anon, authenticated;
