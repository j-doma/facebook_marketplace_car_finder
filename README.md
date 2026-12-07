# Facebook Marketplace Car Automation

A local web app for finding, comparing, and preparing messages for used-car listings on Facebook Marketplace.

## Setup

1. Extract the ZIP and open PowerShell in the project folder.
2. Install dependencies (once): `.\install.bat`
3. Start the app: `.\run.bat`

Open http://127.0.0.1:5000 if it does not open automatically. In Search settings, choose your vehicle models, model-year range, and a US address or ZIP code, then save. Press Ctrl+C to stop. Automated collection requires platform permission.

## Updating

With the app closed, copy `car_finder.db` and `config.json` from your old folder to keep listings, contact history, and settings. Keep your browser profile and database private. To log in directly on Facebook, run `.\setup_facebook.bat` with the app closed.

## Screenshots

![Live vehicle search](img1.png)

*Results dashboard while a vehicle search is running.*

![Search settings](img2.png)

*Search settings for vehicle models and filtering criteria.*
