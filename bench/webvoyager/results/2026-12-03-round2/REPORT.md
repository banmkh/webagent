# WebVoyager round 2: before and after

Protocol: `bench/webvoyager/PROTOCOL-2.md`. 48 tasks; run: before 48, after 48.

| Success | Before | After | Gained | Lost | McNemar p |
|---|---|---|---|---|---|
| **Both judges (primary)** | 9/48 = 18.8% [10%–32%] | 20/48 = 41.7% [29%–56%] | 12 | 1 | 0.003 |
| anthropic/claude-haiku-5.5 alone | 9/48 = 18.8% [10%–32%] | 21/48 = 43.8% [31%–58%] | 12 | 0 | 0.000 |
| openai/gpt-5.4-mini alone | 12/48 = 25.0% [15%–39%] | 25/48 = 52.1% [38%–66%] | 14 | 1 | 0.001 |
| At least one of the two | 12/48 = 25.0% [15%–39%] | 26/48 = 54.2% [40%–67%] | 14 | 0 | 0.000 |
| Opus 5.5 (supplementary) | 8/48 = 16.7% [9%–30%] | 20/48 = 41.7% [29%–56%] | 12 | 0 | 0.000 |
| Majority of the three | 9/48 = 18.8% [10%–32%] | 23/48 = 47.9% [34%–62%] | 14 | 0 | 0.000 |

| Per task | Before | After |
|---|---|---|
| Median seconds | 6.9 | 19.8 |
| Median steps | 2.0 | 3.5 |
| Median LLM calls | 4.0 | 7.0 |
| Total agent cost ($) | 0.1693 | 0.3647 |

Judge agreement, before: κ = 0.82 on 47 answers.

Judge agreement, after: κ = 0.75 on 47 answers.

## Every task

Judges: anthropic/claude-haiku-5.5 / openai/gpt-5.4-mini / Opus 5.5. S = success, N = not, – = no verdict.

| Task | Before | After | Request |
|---|---|---|---|
| Amazon--6 | N/N/N (answered) | N/N/N (answered) | Browse black strollers within $100 to $200 on Amazon. Then find one Among these black strollers with over 20,000 reviews and a rating greater than 4 s |
| Amazon--37 | S/S/S (answered) | S/S/S (answered) | Locate a queen-sized bedspread on Amazon with a floral pattern, and check if it's available in blue color. |
| Amazon--30 | N/N/N (answered) | N/N/N (answered) | Locate the highest-rated fiction book released in 2024 on Amazon, with a minimum of 50 customer reviews. |
| Amazon--39 | N/N/N (answered) | N/N/N (answered) | Locate a travel guide book on Amazon for Japan, published in 2024, with at least 20 customer reviews. |
| Apple--0 | N/S/N (answered) | S/S/S (answered) | Compare the prices of the latest models of MacBook Air available on Apple's website. |
| Apple--10 | N/N/N (answered) | N/N/N (answered) | Find information on the latest (as of today's date) MacBook model, including its key features such as processor type, memory size, and storage capacit |
| Apple--32 | N/N/N (answered) | N/N/N (answered) | Investigate the trade-in value for an iPhone 11 Pro Max on Apple's website. |
| Apple--37 | N/N/N (answered) | N/N/N (answered) | Compare the color options of iPhone 13 Pro, iPhone 14 Pro and iPhone 15 Pro. |
| ArXiv--13 | N/N/N (answered) | N/S/S (answered) | How many articles on ArXiv with 'SimCSE' in the title? |
| ArXiv--32 | N/N/N (answered) | S/S/S (answered) | Locate the latest paper on ArXiv within the 'Nonlinear Sciences - Chaotic Dynamics' category, summarize the abstract and note the submission date. |
| ArXiv--34 | N/N/N (answered) | N/N/N (answered) | Search for the most recent paper related to non-commutative geometry submitted by an author with the first name John. Provide the title and the abstra |
| ArXiv--20 | N/N/N (answered) | N/N/N (answered) | Find the latest paper on 'machine learning in the Statistics section of ArXiv and provide its abstract. |
| BBC News--27 | N/N/N (answered) | N/N/N (answered) | Find the most recent article on BBC News about archaeological discoveries and summarize the main findings and their significance. |
| BBC News--40 | N/N/N (answered) | S/S/S (answered) | Read and summarise a recent story on BBC News about people being injured or killed in wars. |
| BBC News--7 | N/N/N (answered) | N/S/N (answered) | Find a AI-related story under Technology of Business. What is in the first picture in the story? |
| BBC News--36 | N/S/N (answered) | S/S/S (answered) | Look up recent articles in the Africa news section in World, summarize what topics most of these news are about |
| Booking--9 | N/N/N (answered) | N/N/N (answered) | Find hotels for 2 adults in London with a price less than 250 dollars for four days starting from December 25, 2026. You must browse the page and offe |
| Booking--31 | N/N/N (answered) | N/N/N (answered) | Search for hotels in Rio de Janeiro from March 1-7, 2027, check the Brands filter to see which brand has the most hotels and which brand has the fewes |
| Booking--2 | N/N/N (answered) | N/S/N (answered) | Find a hotel in Ohio From December 20th, 2026 to December 23th, 2026 for 3 adults and 2 rooms. |
| Booking--28 | N/N/N (answered) | N/N/N (answered) | Find a hotel in Dubai with a swimming pool, for a week-long stay from February 22 to February 29, 2027. |
| Coursera--26 | S/S/S (answered) | S/S/S (answered) | Identify a Specialization on Coursera that offers an overview of 'Renewable Energy'. The Specialization should be beginner-level and include a course  |
| Coursera--37 | N/N/N (answered) | S/S/S (answered) | Browse the Coursera homepage and list at least three free courses. |
| Coursera--27 | N/N/N (answered) | S/S/S (answered) | Search for a Specialization on Coursera about 'Data Visualization' that includes a project. Provide the name of the Specialization, the institution of |
| Coursera--19 | N/N/N (answered) | S/S/N (answered) | Identify a course on Coursera that provides an introduction to Psychology, list the instructor's name, the institution offering it, and how many hours |
| ESPN--23 | N/N/N (answered) | S/S/S (answered) | Find the result of the latest basketball game between the Miami Heat and the New York Knicks, including the final score and top rebounder from the mat |
| ESPN--13 | N/N/N (answered) | N/N/N (answered) | Identify today's top headline in the Basketball section of ESPN, and summarize the main points of that article. |
| ESPN--5 | N/N/N (answered) | S/S/S (answered) | Identify the top scorer in the NBA from the latest completed game and note down the points scored, the team they play for, and their position on the t |
| ESPN--25 | N/N/N (answered) | N/N/N (answered) | Identify the player with the most assists in the latest NBA game and show me the assists, the team they play for, and their position. |
| GitHub--34 | N/N/N (answered) | N/N/N (answered) | Search for an open-source project on GitHub related to 'Protein prediction' and identify the project with the highest number of forks. |
| GitHub--24 | N/N/N (answered) | S/S/N (answered) | Locate the GitHub repository for the open-source project "angular" and identify the last three issues closed. |
| GitHub--38 | N/S/N (answered) | N/S/N (answered) | Identify and report the most popular (by stars) open-source repo related to cybersecurity on GitHub. |
| GitHub--36 | N/N/N (answered) | N/S/S (answered) | Identify a new open-source project on GitHub related to 'AI agriculture' that created in 2022, and note its main programming language and description. |
| Google Flights--41 | N/N/N (answered) | –/–/– (stopped) | Choose one way business class ticket from Hong Kong to Glacier National Park on 8 March 2027, offering a 1 stop ticket. |
| Google Flights--34 | N/N/N (answered) | N/N/N (answered) | Compare business class flight options from Lisbon to Singapore for a one-way trip on March 15, 2027, select one of the flights and see which websites  |
| Google Flights--40 | N/N/N (answered) | N/N/N (answered) | Browse destinations on the Google Flights homepage from Seattle, look at destinations on a map, and recommend some famous places to travel that are wi |
| Google Flights--1 | –/–/– (card_limit) | N/N/N (answered) | Show me the list of one-way flights today (February 17, 2027) from Chicago to Paris. |
| Google Map--35 | S/S/S (answered) | S/S/S (answered) | Search for a natural reserve in Texas called Big Bend National Park and gather its Basic Information. |
| Google Map--8 | S/S/S (answered) | S/S/S (answered) | Find a place to climb within 2 miles of zip code 90028. |
| Google Map--6 | S/S/S (answered) | S/S/S (answered) | Find all Uniqlo locations in Chicago, IL. |
| Google Map--2 | S/S/S (answered) | S/S/S (answered) | Find Apple Stores close to zip code 90028 |
| Huggingface--8 | N/N/N (answered) | S/S/S (answered) | Retrieve an example of a pre-trained language model in natural language processing and identify the tasks it is specifically designed for, like transl |
| Huggingface--12 | N/N/N (answered) | N/N/N (answered) | Find the most recently updated machine learning model on Huggingface which focuses on Error Correction. |
| Huggingface--16 | N/N/N (answered) | S/S/N (answered) | Find information on the latest (as of today's date) pre-trained language model on Huggingface suitable for text classification and briefly describe it |
| Huggingface--18 | N/N/N (answered) | N/N/N (answered) | Look up TRL's forward modelling in the hugging face documentation on how to add a margin to a loss. |
| Wolfram Alpha--21 | S/S/S (answered) | S/N/S (answered) | Calculate (1+0.1*i)^8 + (1−0.2*i)^8 where i is a complex number. |
| Wolfram Alpha--23 | S/S/N (answered) | S/S/S (answered) | Calculate the population growth rate of Canada from 2020 to 2023 using Wolfram Alpha. |
| Wolfram Alpha--20 | S/S/S (answered) | S/S/S (answered) | Compute the integral of 3e^(2x) from x=0 to x=5. |
| Wolfram Alpha--33 | N/N/N (answered) | N/N/N (answered) | Identify the electrical energy output of a hydroelectric power plant named Itaipu Dam in 2023 using Wolfram Alpha. |
