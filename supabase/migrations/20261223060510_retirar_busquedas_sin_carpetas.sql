-- Reemplazadas por search_chunks y rank_visible_documents, que respetan las carpetas.
revoke execute on function public.match_document_chunks(uuid, extensions.vector, integer) from service_role;
revoke execute on function public.rank_documents(uuid, extensions.vector) from service_role;
