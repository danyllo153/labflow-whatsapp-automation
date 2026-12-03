-- 144 desfazer: tira só as fábricas padrão que nada usa (sem load e sem apelido). As que já têm load ou apelido ficam.
BEGIN;

DELETE FROM fabricas f
 WHERE f.nome IN ('AQA', 'CON', 'COL', 'UCH', 'ITA', 'TMG')
   AND NOT EXISTS (SELECT 1 FROM loads l WHERE l.fabrica_id = f.id)
   AND NOT EXISTS (SELECT 1 FROM app.fabrica_apelidos a WHERE a.fabrica_id = f.id);

COMMIT;
