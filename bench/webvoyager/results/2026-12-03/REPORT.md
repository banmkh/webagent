# WebVoyager sample: results

Protocol: `bench/webvoyager/PROTOCOL.md`. Tasks: 48 (run: 48).

## Success

| Measure | Result [95% Wilson] |
|---|---|
| **Primary: both judges say SUCCESS** | **2/48 = 4.2% [1%–14%]** |
| anthropic/claude-haiku-5.5 alone | 3/48 = 6.2% [2%–17%] |
| openai/gpt-5.4-mini alone | 9/48 = 18.8% [10%–32%] |
| At least one judge | 10/48 = 20.8% [12%–34%] |
| Primary, without the one "continue" | 2/48 = 4.2% [1%–14%] |

Judge agreement on 47 judged answers: 83%, Cohen's κ = 0.26.

## By site

| Site | Success | Outcomes | Median steps | Median s |
|---|---|---|---|---|
| Amazon | 0/4 | answered 4 | 4.5 | 21 |
| Apple | 0/4 | answered 4 | 1 | 6 |
| ArXiv | 0/4 | answered 4 | 2.5 | 10 |
| BBC News | 0/4 | answered 4 | 1.5 | 8 |
| Booking | 0/4 | answered 4 | 3 | 15 |
| Coursera | 0/4 | answered 4 | 3.5 | 13 |
| ESPN | 0/4 | answered 3, stopped 1 | 1.5 | 6 |
| GitHub | 1/4 | answered 4 | 2.5 | 11 |
| Google Flights | 0/4 | answered 4 | 6 | 22 |
| Google Map | 1/4 | answered 4 | 2.5 | 11 |
| Huggingface | 0/4 | answered 4 | 2 | 10 |
| Wolfram Alpha | 0/4 | answered 4 | 2 | 9 |

## By reference type

- `golden`: 1/12 = 8.3% [1%–35%]
- `possible`: 1/36 = 2.8% [0%–14%]

## Cost and time

- Agent: $0.179 in total, median $0.0035 per task, $0.0896 per success. Judges: $0.194.
- Time per task: median 11 s, max 44 s. Steps: median 2.5, max 13. LLM calls: median 5.
- Continued once: 1 tasks. Confirm cards accepted: 44. Runs repeated before the first step: 0.

## Every task

| Task | Outcome | Judges | Steps | Task text | Answer |
|---|---|---|---|---|---|
| Amazon--12 | answered | N/S | 5 | Check reviews for a Ride On Car with 100+ reviews & 4+ stars rating on Amazon. Give me the top review about this Ride On Car. | I searched Amazon for "Ride On Car", sorted the results by average customer review, and opened the top-rated match: the Peg Perego John Deere Ground Force Extra-Large 12 volt Ride-On Tractor with Trai |
| Amazon--14 | answered | N/N | 6 | Find the new surge protector on Amazon with 6 to 8 outlets under 25 dollars with customer reviews above 4+ stars. | I searched Amazon for "surge protector 6-8 outlets", sorted by Newest Arrivals, applied the 6 to 8 Outlets filter, and opened the top result: the HANYCONY 6 Ft Extension Cord Flat Wall Plug Surge Prot |
| Amazon--7 | answered | N/N | 4 | Browse the women's hiking boots on Amazon and filter the results to show only those that are waterproof and have a rating of at least 4 stars and size 6. | The page shows Amazon search results for "women's hiking boots" (over 6,000 results), sorted by "Avg. Customer Review" [s1]. The listed items are waterproof women's hiking boots, including the Moab 3  |
| Amazon--27 | answered | N/N | 0 | Look for a USB-C hub on Amazon compatible with MacBook Pro, featuring at least 4 ports, including HDMI and SD card reader. The price should be under $50. Select | I didn't understand your request. Could you rephrase or let me know what you'd like to do? |
| Apple--12 | answered | N/N | 1 | What Apple Repair ways are mentioned on apple website, answer 2 of them. | I couldn't find that on this page. |
| Apple--19 | answered | S/N | 1 | On Apple's website, what is the slogan for the Mac and what is the slogan for the Macbook pro. | The Mac section's slogan is "Explore the lineup." [s1] The MacBook Pro slogans are "A powerful laptop for every kind of pro." for the 14"/16" M6 model [s4] and "The most advanced MacBook Pro with the  |
| Apple--3 | answered | N/N | 1 | Find the latest model of the iPhone and compare the price and screen size between the pro and pro max. | Đã mở trang so sánh iPhone (apple.com/iphone/compare/). Trang hiện đang hiển thị hộp chọn quốc gia/khu vực (Việt Nam) chồng lên nội dung, nên bảng so sánh thông số (kích thước màn hình, giá) chưa hiển |
| Apple--15 | answered | N/N | 2 | On Apple's website, how many different types of keyboards are available when customizing your 14-inch MacBook Pro? | Done so far: clicked "MacBook Pro". Tell me what to do next. |
| ArXiv--17 | answered | N/N | 4 | Find the paper 'GPT-4 Technical Report', when was v3 submitted? | I couldn't find that on this page. |
| ArXiv--28 | answered | N/N | 5 | Search 'Poly encoder' by title on ArXiv and check whether the articles in the search results provide HTML access. | I searched arXiv for "Poly encoder" with the field set to Title and ran the search. The results page loaded, but the current page text shows only the search form and help text — no result items or HTM |
| ArXiv--22 | answered | N/N | 1 | Locate the ArXiv Help section and find instructions on how to subscribe to daily listing emails for new submissions in a specific category. | The evidence only shows the arXiv Help link in the site footer and general arXiv navigation; it does not include any Help page content or instructions about subscribing to daily listing emails for new |
| ArXiv--16 | answered | N/N | 1 | Locate the latest research about gravitational waves that were uploaded to ArXiv this week and provide a brief summary of one article's main findings. | The gr-qc recent listing (Wed, 2 Dec 2026) includes several gravitational-wave papers, e.g. "Separating the strong field from the mass in gravitational-wave scattering by Kerr black holes" [f11], "Ang |
| BBC News--25 | answered | N/N | 2 | Find the most recent sports analysis article on BBC News related to the English Premier League and summarize its key insights. | The evidence contains a BBC Sport live page on the Premier League, but it is a live text/score update page, not an analysis article [f1][f2][f3]. Its live entries cover late goals and results: Bradley |
| BBC News--11 | answered | N/N | 1 | Find out how many teams are in the Scottish Premiership of the Football Tournament and when did the Hibernian team's most recent match start? | The evidence does not state how many teams are in the Scottish Premiership. Hibernian's most recent match shown (Kilmarnock v Hibernian) started at 20:34 GMT, with the goal update at 20:49 GMT [s6][s3 |
| BBC News--41 | answered | N/N | 1 | Find Golf in BBC News, check the Leaderboard at this point in Women's Majors and count which country has the most players in the top 20? Which player has the be | Done so far: clicked "Sport". Tell me what to do next. |
| BBC News--13 | answered | N/S | 3 | Search for recent news related to Trump and summarize the main points. | Recent news related to Trump: - Trump condemned the decision to strip John Wayne's name from a California airport, criticising Orange County officials for "unfairly" voting to rename John Wayne Airpor |
| Booking--42 | answered | N/N | 3 | Search for a hotel in Hokkaido for the period March 1 to March 7, 2027, with a rating of 9+, check out its user reviews, which categories are greater than 9 and | That step was just completed (clicked "Select datesCheck-in date — Check-out date"); stopping so it isn't repeated. |
| Booking--39 | answered | N/N | 3 | Find a pet-friendly hotel with parking available in downtown Toronto for the stay of February 24-26, 2027. | The page shows Toronto hotel search results, but nothing in the evidence confirms a pet-friendly hotel with parking in downtown Toronto for Feb 24–26, 2027. What was done: the search box was filled wi |
| Booking--3 | answered | N/N | 13 | Find a hotel with 4 star and above rating in Los Angeles for 3 days from Dec 18th, 2026. | Tôi đã thực hiện tìm kiếm khách sạn tại Los Angeles với các tiêu chí: nhận phòng từ Thứ Sáu, ngày 18 tháng 12 năm 2026, thời gian 3 ngày và lọc theo hạng 4 sao trở lên. Tuy nhiên, trang kết quả hiện t |
| Booking--30 | answered | N/N | 0 | Search for hotels in London from March 20 to March 23, 2027, on Booking. How many hotels are left after applying the Breakfast included and Fitness center filte | I could not work out how to do that step on this page. Please do that part yourself, or ask in another way. |
| Coursera--6 | answered | N/N | 2 | Identify a course on Coursera related to 'Artificial Intelligence for Healthcare' and note the course duration along with the number of quizzes in Assessments. | The Google AI for Healthcare Professionals Specialization on Coursera is a 4-course series that takes **4 hours to complete** (under 5 hours) [s2][s4]. The evidence does not state the number of quizze |
| Coursera--4 | answered | N/N | 3 | Identify a course or Specialization on Coursera that helps business process management with with a rating 4.7. | I couldn't find that on this page. |
| Coursera--34 | answered | N/S | 4 | Find the course on Coursera named 'Essentials of Global Health'. Determine the instructor of this course and summarize his bio, note if there are any additional | The instructor of the Coursera course **Essentials of Global Health** is **Richard Skolnik**, affiliated with Yale University [s2][s4]. On his bio: the evidence only shows that he has **1 course** and |
| Coursera--33 | answered | N/N | 5 | Find a beginner level Coursera course related to "Internet of Things (IoT)" with a high rating. Provide the course name, instructor's name, and a brief summary  | I searched Coursera for "Internet of Things" and applied the Beginner level filter, which returned 12,460 beginner results. The top beginner-level IoT courses now shown include: "An Introduction to Pr |
| ESPN--17 | stopped | –/– | 5 | Check out the NBA Basketball Power Index 2023-24 to see which teams are in first place and which are in last place. | Stopped: the last two steps changed nothing on the page. |
| ESPN--41 | answered | N/N | 2 | Find out which four teams the NFC North contains in the NFL on ESPN. | I couldn't find that on this page. |
| ESPN--35 | answered | N/N | 0 | Browse ESPN to find out when the next game of the Los Angeles Lakers will start. Then navigate to the ticket purchasing website from ESPN, what is the cheapest  | On this page I can: - **Answer questions** about what the page shows, citing the parts I used. - **Operate the page** for you: fill fields, choose options, click buttons and links (search, filters, op |
| ESPN--42 | answered | N/N | 1 | Check out NCAAM standings on ESPN, what are the teams with equal wins and losses in the America East Conference currently? | That step was just completed (clicked "NCAAMNCAAM"); stopping so it isn't repeated. |
| GitHub--14 | answered | N/N | 5 | Locate the repository for the open-source project "vscode" and identify the top three contributors. | The repository is **microsoft/vscode** on GitHub, the open-source "Code - OSS" project where Microsoft develops Visual Studio Code with the community [s1][s4][s3]. Regarding the top three contributors |
| GitHub--11 | answered | N/N | 3 | Find a newly created open-source project on GitHub related to 'climate change' that has been initiated in January 2023; check the main programming language used | I searched GitHub for "climate change" from the homepage search box. The search was submitted, but the current page still shows the GitHub homepage — the results page has not loaded yet, so I cannot y |
| GitHub--20 | answered | N/N | 2 | Open GitHub Copilot's FAQs to find the official answer to when Copilot chat can be used on mobile. | I couldn't find that on this page. |
| GitHub--3 | answered | S/S | 1 | Find out how much more package storage the Enterprise version has over Team in GitHub Pricing. | Enterprise has 50GB of Packages storage [f13], while Team has 2GB [f12]. So Enterprise includes 48GB more package storage than Team. |
| Google Flights--15 | answered | N/N | 6 | Compare the prices and total duration of non-stop flights from New York to Tokyo Narita Airport departing on February 12th, 2027, and returning on February 26th | Done so far: clicked "Destination, Select multiple airports"; clicked "Where else?"; filled "Where from?" = "New York"; clicked "New York, USA"; clicked "Explore destinations". Tell me what to do next |
| Google Flights--17 | answered | N/N | 4 | Find the cheapest round-trip flight from New York to Paris leaving on December 27, 2026, and returning on January 10, 2027. | Đã tìm chuyến bay khứ hồi New York → Paris: đi ngày 27/12/2026, về ngày 10/01/2027. Kết quả hiển thị trên trang Google Flights với giá vé từ 131,3M₫ (mức thấp nhất trong danh sách). Bạn có thể chọn ch |
| Google Flights--29 | answered | N/N | 6 | Compare the prices and total travel time of non-stop flights from Mexico City to Frankfurt, departing on March 5, 2027, and returning on March 15, 2027. | Đã tìm chuyến bay khứ hồi Mexico City → Frankfurt khởi hành 5/3/2027 và về 15/3/2027, lọc sân bay đến là Frankfurt (FRA) và nhấn Search. Tuy nhiên trang kết quả hiện tại chỉ hiển thị hộp thoại chọn ng |
| Google Flights--16 | answered | N/N | 6 | Find the cheapest one-way flight from New York to Tokyo departing on January 15, 2027, and provide the airline and total flight duration. | Stopped before clicking "Search" again: I was going back and forth between the same pages. |
| Google Map--11 | answered | N/N | 4 | Locate a large store in Washington that has kids' and maternity products, also check if it has a parking lot. | Done so far: filled "Search Google Maps" = "large store kids maternity products Washington"; clicked "Search"; clicked "Village Maternity". Tell me what to do next. |
| Google Map--18 | answered | N/S | 3 | Find a route between Chicago to Los Angeles, then print the route details. | I opened Google Maps Directions, set the starting point to Chicago and the destination to Los Angeles, and ran the search. The directions page now shows the route from Chicago to Los Angeles, but the  |
| Google Map--21 | answered | N/N | 2 | Identify the nearest bus stop to the corner of Elm Street and Oak Street in Massachusetts. | The nearest bus stop to the corner of Elm Street and Oak Street in Massachusetts is the bus stop near Elm Street and Oak Street [s1]. |
| Google Map--22 | answered | S/S | 2 | Find a Best Buy store near zip code 33139. | I searched Google Maps for "Best Buy near 33139" and opened the result. The nearest Best Buy is located at 1131 5th St, Miami Beach, FL 33139, United States (Floor 3 · Fifth and Alton). It's an electr |
| Huggingface--29 | answered | N/N | 1 | Summarize the description of the recent open-source NLP model released on Hugging Face for medical summarization. | I couldn't find that on this page. |
| Huggingface--5 | answered | N/S | 3 | Find a model released on Hugging Face for recipe generation. Retrieve the information of the model, including its name, model size and tensor type. | I searched Hugging Face for "recipe generation" and opened the model page for flax-community/t5-recipe-generation. The model is named "flax-community/t5-recipe-generation" (a Text Generation / text2te |
| Huggingface--11 | answered | N/S | 1 | Identify the latest updated image to video model available on Huggingface and summarize its main features. | The most recently updated image-to-video model is **Lightricks/LTX-2.5** [s6]. Main features: - Task: Image-to-Video [s6] - Updated 6 days ago [s6] - 3.06M downloads and 13.8k likes [s6] (Note: sand-a |
| Huggingface--20 | answered | N/N | 3 | Locate a pre-trained natural language processing model on Hugging Face that specializes in named entity recognition (NER), confirm that the model was last updat | The model is **huggingface-course/bert-finetuned-ner** — a Token Classification (NER) model updated Dec 6, 2022, with 79 downloads shown [f19][s8]. However, its download count is only 79, not 1M+ [s8] |
| Wolfram Alpha--13 | answered | N/N | 2 | What is 10,000 US dollars worth now in 1980 and in 1970? | I entered your query "10,000 US dollars in 1980 and 1970" into the WolframAlpha input field and clicked Compute. The results page for that query is now open, showing the inflation-adjusted value of $1 |
| Wolfram Alpha--32 | answered | N/S | 2 | Print all prime numbers between 1000 and 1200 using Wolfram alpha. | I entered "prime numbers between 1000 and 1200" into the WolframAlpha input field and clicked the Compute input button. The query was submitted and the results page for that computation is now display |
| Wolfram Alpha--25 | answered | N/N | 2 | Calculate the final position and velocity of a projectile launched at 45 degrees with an initial speed of 30 m/s after 3 seconds. | I entered your projectile query into Wolfram\|Alpha and clicked Compute. The input was: "projectile launched at 45 degrees with initial speed 30 m/s, position and velocity after 3 seconds." The results |
| Wolfram Alpha--17 | answered | N/N | 3 | Show the average price of movie ticket in Providence, Nashville, Boise in 2023. | I entered the query "average movie ticket price in Providence, Nashville, Boise in 2023" into the WolframAlpha input field and clicked Compute. The results page is now loading the computed answer for  |
