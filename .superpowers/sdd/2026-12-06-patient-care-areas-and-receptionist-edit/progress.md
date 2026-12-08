# SDD ledger — plan: docs/superpowers/plans/2026-12-06-patient-care-areas-and-receptionist-edit.md

Ruling: Keep one patient identity and persist multiple care areas as associations. The booking picker represents each association as a patient-area option. Receptionists can correct profile details and manage associations without changing the patient ID.

## Completion

- Added `patient_care_specialties`, backfilled existing patient default areas, and updated schema version to 4.
- Registering the same normalized name/date of birth with a new care area adds that area to the existing patient. Registering the same area again is a no-op. No duplicate override or prompt is used.
- Book a visit lists one entry per patient-area association. Selecting the entry selects its area and filters clinician recommendations. A successful booking also stores that area association.
- Added a receptionist-only edit endpoint and dialog for name, date of birth, phone, email, areas of care, and default area. Collision checks run in the service; linked appointments and notes remain on the same patient ID. Patient portal login email is updated when reception corrects the email.
- Added Cardiology as an area choice to the previously appointment-linked profile after the prior duplicate cleanup had removed its duplicate rows.
- Verification: 81 unittest tests passed; JavaScript syntax, Python compilation, and HTML structure checks passed. Live database has no duplicate normalized patient identities, no foreign-key errors, and the preserved patient has Primary Care and Cardiology choices.
- The service initialization restored the standard synthetic demo staff/patient seed because the staff table was empty. The local demo now has four unique patient profiles.
