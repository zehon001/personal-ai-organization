ALTER TABLE pilot_answers DROP CONSTRAINT pilot_answers_project_id_question_platform_sdk_version_key;
ALTER TABLE pilot_answers ADD COLUMN revision integer NOT NULL DEFAULT 1 CHECK(revision>0),
 ADD COLUMN supersedes_id uuid UNIQUE REFERENCES pilot_answers;
CREATE UNIQUE INDEX qa_record_version ON pilot_answers(project_id,question,platform,sdk_version,revision);
CREATE TRIGGER qa_record_immutable BEFORE UPDATE OR DELETE ON pilot_answers FOR EACH ROW EXECUTE FUNCTION pao_immutable();
