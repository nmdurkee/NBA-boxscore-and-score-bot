# README.md

## Project Description
This project is a Python-based NBA boxscore and score bot that provides real-time updates and statistics for NBA games. It is designed to be a customizable and easy-to-use tool for sports enthusiasts and developers alike.

## Features
- Real-time NBA game scores and updates
- Boxscore statistics for each game
- Configurable environment variables for customization
- Easy-to-use command-line interface for running the bot

## Requirements
- Python 3.7 or higher
- Requests library (for API calls)
- Additional libraries as specified in `requirements.txt`

## Installation
1. Clone the repository:
   ```bash
   git clone https://github.com/nmdurkee/NBA-boxscore-and-score-bot.git
   cd NBA-boxscore-and-score-bot
   ```
2. Install the dependencies:
   ```bash
   pip install -r requirements.txt
   ```

## Configuration
Create a `.env` file in the root directory with the following variables:
- `API_KEY=your_api_key`
- `OTHER_CONFIG_OPTION=value`

## Running the Bot/App
To run the bot, use one of the following commands:
```bash
python -m bot
# or
python main.py
```

## Deployment (optional)
Consider using a cloud platform or a server for deploying the bot to run continuously, set up with schedule and environment variables as needed.

## Troubleshooting
- Ensure all dependencies are installed as per `requirements.txt`.
- Check your environment variable configurations if you encounter API or runtime issues.

## Contributing
You are welcome to contribute to this project! Please follow the standard GitHub workflow:
1. Fork the repo
2. Create your feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a pull request

## License
This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.