# Prompts

A log of the prompts used to develop this project.

1. Let's start a new project called 'awful'. We're already in this directory, so do your work here. This will be a python project, developed in virtualens, and use 'uv'. I'll use git to manage this project too.

2. Change the author to be "Michael Davies" with email address "michael@the-davies.net"

3. I want to be a bit more focused in developing this app, so please write all prompts for this project to PROMPTS.md as we go.

4. You don't need to record my answers to your questions if they are simple yes and nos.

5. Let's create a CLAUDE.md file for this project. The project is named "awful" and is an Australian Football League (AFL) tipping app. Let's start with these guidelines: 1. Everything looks premium. Every user-facing surface should feel polished and high-end, not like a default template: consistent spacing and type, a considered colour palette, smooth transitions, and careful empty, loading and error states. Check the result visually (e.g. screenshots at desktop and mobile sizes) rather than assuming it looks right. 2. Shorter messages. Keep replies to the user brief: lead with the outcome, skip the play-by-play, and only include detail they need to act on. 3. Never send anything without asking. Get explicit approval each time before anything leaves this machine, e.g. git push, creating repos or PRs, publishing, or posting to any external service. Approval for one send doesn't cover the next.

6. yes, please include the instruction to log prompts in PROMPTS.md in CLAUDE.md too

7. Also add a guideline that all development should be done in a visrtualenv, and that any dependencies installed should only be done in the venv too.

8. Let's do our first local git commit, so we have a baselkine for development. We won't push to github until later.

9. Let's start a SPEC.md file. We'll have the following sections: Purpose, Tech Constraints, Requirements, Out of Scope, Acceptance Criteria, Future Work (noting that Future Work is a list of future ideas that I'm thinking about including, but aren't to be implemented yet).

10. Purpose: 'awful' is a small app for predicting Australian Football League (AFL) game results. There is a CLI and a web app.

11. Under Tech Constraints list python3 for the engine and CLI, using uv & virtualenvs. For the web app, html, css, javascript. For local storage, sqlite.

12. All Requirements, Out of Scope, Future Work should be numbered like this: RX, OX, FX where X is a number identifer.

13. Let's add some requirements. R1: If there is no local database, retrieve the last 10 years of men's AFL game data from a public source, like api.squiggle.com.au, and then store it in a local sqlite database. R2: If there is a local database already, check the public source to see if there is newer data available, and if so, add that to the local database. This needs to include up and coming games, i.e. games that are scheduled for the current season but have not yet been played. R3: Create APIs to access that local database so we can retrieve data that would be helpful for tipping predictions. For example, what are the current premiership table positions of two teams? What is the head-to-head record for these two teams? What is this team's record at this ground? What is the win-loss streak for this team up to this point in the season? There will be more such requirements that come later. R4: We will have a pluggable prediction framework with a common API. For these 2 teams at this ground, what does this prediction framework say will be the winner? We will then have multiple prediction engines that can answer that question (we will specify the functionality of the prediction engines later). R5: When starting awful it shall determine what the current round is (if run during the AFL season) and display the games for the current round. R6: For the current round, we will display the predictions made by each of the prediction engines.

14. if run outside the season, and the fixture is available, show the first round of the next season. But if not, display the historical results of the prediction engines.

15. The "last 10 years" should include the last 10 completed seasons of data.

16. The first prediction engine should simply be based on which team is higher on the ladder currently. For the first round of the season, simply use the ladder positions of where the teams ended up at the end of the previous season. What I've implicitly said is that we will build the CLI first. Please have a think and see what I'm missing for a first pass.

17. All your suggestions sound great, include that. Add your suggestions to out of scope. And leave Acceptance Criteria empty for now. You can add finals to the out of scope for now too.

18. ok, let's plan out how we are going to build this

19. Let's include the webapp as future work

20. let's checkpoint all the work we've done so far

21. I think we should fix that! First, populate a simple README.md file. Let's create a new github project under the "mrda" user with the same project name "awful", and  let's push what we have so far there. It can be a public project.

22. I think we're ready to implement milestone 1

23. how do I run this from the command line myself right now?

24. let's do m2

25. Let's move onto m3

26. please go ahead and request squiggle data

27. implement m4

28. Let's do the ladder check you suggest

29. Please continue to m5

30. Please display times in the localtime where the game is being played. For example "7:30pm ACST" or "2pm AEST"

31. Let's add a new requirement to display historical data (so update SPEC.md). I'd like to be able to display a result from history, e.g. "awful round 2021 6" displays round 6 from 2021 in the same format as a round from the current year, but displays the game result, win, loss, draw and the final scores.

32. push all these commits

33. Build out a fully README.md, giving examples of how to use awful in its current state

34. License this software as GPLv2

35. Oh, yes, gplv2 or later is what i want

36. Squash the unpushed 3 commits into one.

37. and push that

38. Prediction engines should be named, make that a requirement. The first prediction engine, based upon ladder position, should be called "Ladder". We'll use the name when displaying what each prediction engine predicts

39. Provide me a status of where we are at with our milestones

40. let's do m6

41. That's great, but can you add a predicted margin for the ladder prediction engine that is displayed next to the prediction?

42. I'm going to be adding quite a few prediction engines, so perhaps we'll add the prediction for each engine as a separate line under each game, properly indented. One line per prediction engine. Where the current prediction engine prediction is listed (i.e. on the same line as each game) I'd like to see the majority viewpoint of the prediction engines, including an average of the margins. For now we'll use equal weighting for the prediction engine predictions. Update SPEC.md appropriately.

43. Let's add a new prediction engine called "Home ground". This one simply picks the team who is playing at their home ground. There's a few gotchas with this one. If two teams are playing who share a home ground, say Collingwood and Richmond at the MCG, pick the "home team" i.e. the team listed first, but halve the margin prediction. If two teams are playing and it's not the home team for either of them, i.e. Adelaide and Melbourne playing in Darwin, choose the team listed first but with a one point margin. Add a reworded version of this requirement to SPEC.md as well.

44. Ok, let's make a few updates. The MCG is the home ground for Collingwood, Richmond, Melbourne, and Hawthorn. Docklands is the home ground for St Kilda, Western Bulldogs, North Melbourne, Essendon, and Carlton. Don't consider Marrara, Manuka, Traeger Park, Bellerive or Eureka as home grounds

45. Remove york park as a home ground, and then list the teams with their home grounds for me to check

46. Squish the last 3 commits

47. ok, let's create a "consensus percentage" capability. We need a table which documents how much consideration is given to a prediction engine, and then use that to determine consensus for each game. Let's start by saying that "Ladder" should be 60% of the decision making, and "Home Ground" should be 40% (note I'd like "Home ground" to be "Home Ground" everywhere too). The user should have a new command "awful consensus" to display the consensus ratings, and a subcommand to change the ratings, which would then be persisted in the database.

48. Let's checkpoint these commits

49. Let's push (mea culpa)

50. Let's add another prediction engine: Streak. We want to choose teams that are on a winning streak. Score these as one point per consecutive win. The team with the biggest score is what is selected here. Give this a consensus rating of 20% by default, reducing the default values for the other two prediction engines by 10% each.

51. And another prediction engine called "Head to Head". This one considers the historical results of the two teams. The predicted team is the one who has won more games against its opponent, but it should be chronologically weighted, more recent wins should count more than wins from years ago.

52. Let's change the defaults. head to head and stream to 10% each, home ground to 20%, ladder to 60%

53. And let's add another prediction engine, "Break". Break looks at how much of a break a team has had since it's last game. For the first round of a season, all teams should be rested and have a value of 10 days. Otherwise, for each team playing calculate the number of days since they've last played. Select the team who has had the greater rest. Increase the margin if there is a significant break (i.e. a team is coming off a bye). Break should have a default consensus rating of 10% (so reduce ladder by 10%).

54. reduce break to 5%, and increase home ground by 5%

55. Alright, one more prediction enginer, "Travel". Choose the team who has had to travel less. For example, if Adelaide is playing Collingwood at Adelaide Oval, then Adelaide does not have to travel, but Collingwood does, so choose Adelaide. Because Collingwood rarely ventures out of Victoria and Adelaide travels every other week on average, increase the margin of Adelaide's win prediction. If both teams are traveling, say Sydney is playing WCE in Darwin, favour neither team. If both teams are local, say North Melbourne is playing Essendon at Docklands, favour neither. Give this a defaults consensus rating of 5%, and adjust ladder downwards accordingly.

56. push the commits

57. list the miestones and their status please

58. Let's implement milestone 7

59. What would you suggest the defaults consensus ratings should be?

60. Yes, make these the defaults, including Break at 5%.

61. push them commits!

62. let's do m8

63. Let's add a new feature, so please update SPEC.md accordingly. Let's add a "awful table <year> [<round>]" command that displays the premiership table at that point of time. <round> is optional, if not specified it provides the afl premiership table at the end of the year.

64. Ok, slight correction for display the premiership table before the season starts. In this case, i.e. running "awful table 2027" right now should display the final table positions after the end of the 2026 season

65. Let's squish the last two commits

66. What other prediction engines could we include that are based on statistics (and not things like players selected, professional tipsters, betting odds)?

67. Ok then, let's add Elo as a prediction engine. If you need my input, just ask. Otherwise implement and give it a default consensus percentage of 5%.

68. let's reexamine the consensus weights again. What do you suggested each percentage should be? Please use all of them, with none less than 5%.

69. Please display the prediction engines in consensus percentage ordering under each game.

70. What other prediction engine ideas did you previously recommend?

71. Ok, let's lean into these. Please implement a "Margin Rating" prediction engine. Just give it a 5% consensus default for now.

72. Let's add in the "Form" prediction engine as you suggested.

73. One more prediction engine first! Let's add in the "Percentage" prediction engine as you suggested. I like this one because higher scoring teams have the capacity to win more often.

74. Yes, please retune the weights. But please set the lowest weight to 3%.

75. what else can I do to improve the tipping performance?

76. I like the idea of option 1, but before we can do that we need to improve the margin tipping of streak, break, and ladder. What do you suggest?

77. That sounds really wise, please implement as suggested.

78. Let's commit these changes and push to github first.

79. Let's look at build option 1, but make sure you can give me a comparison at the end about whether the change was worthwhile or not.

80. Let's add the hybrid approach to maintain the tipc correct while improving the margin a little

81. Let's try expanding the dataset to the last 15 years. Please give me a before and after to see if tipping accuracy improved from doing so. Consequently, don't commit until I can digest the results.

82. Revert please. We don't want 15 seasons of data based on what you've told me.

83. Let's make it easy for people using this project. Copy the database to a new directory and save it as data/awful.db Now create a setup.sh script in the top-level directory that copies data/awful.db to ~/.local/share/awful/awful.db

84. Nah, it's ok as is. But feel free to remind me to update the example database if we make changes.

85. Let's add a subcommand to "engines". Let's add an "explain" option which explains how each prediction engine works in detail.

86. Would there be an improvement to tipping accuracy if I allowed you to adjust the consensus percentages down to zero? If so, what's the best consensus percentages based on the 10 years of data we're using?

87. You gave me some other ideas for improving tipping accuracy, add them into SPEC.md as future work. And remove the Acceptance Criteria section.

88. Update README.md - it's out of date, only specifying 6 prediction engines in the introduction.

89. Just a couple of usability things. awful table should have the year as being optional. If not provided it should default to the current year. Also, wherever --help is available, -h should do the same too.

90. I think the CLI is pretty much complete, thank you!

91. Let's update the version to 0.2 and start work on the web front-end. Since we have a functioning CLI, let's keep that, and add in a limited functionality web front-end. Let's plan out the development of this next interface (but not implement). Here's some requirements: We want to select the year and the round, perhaps with a drop down. If it is for future games, we want to see what the consensus predicts - but perhaps hiding the results of the prediction engines behind a hidden expandable section. If we select games/seasons in the past, we want to see how the consensus and prediction engines went against reality, using the same interface as for future games, but using the ticks and crosses you have in the CLI. Let's plan that out for me to look at.  We want to serve it using python, and for it to look modern, fun, and a little bit whimsical.

92. Ok, here's my answers: 1. Happy to go with your recommendations. 2. Just assume offlien, no updating required from front-end. 3. Please include team badges in correct colors. 4. Just the rounds for the moment.  But I will add a new requirement: Can you have a tally at the top of the screen of how many picks the consensus engine has got right this season up until this point. This should work for historical seasons and rounds, and for the current season and round too.

93. Let's start W1

94. Please go ahead with W2

95. Ok, before we go any further we need to sort out scoring in the web interface. I only want the round correct score ("You got 7 of 9 right! 77%") not the whole season. Can you adjust that?

96. Just a few minor changes: 1. The subtitle needs to change from "Footy tips from ten engines and one consensus" to "Can I be a less awful footy tipster?". 2. Instead of "You got 5 of 9 right!" or similar for the round score, say "awful got 5 of 9 right!"

97. The team logos could be updated I think. Can we have vertical striped flags of the team colours, cut into the same size circle? We don't need the team abbreviation on them either.

98. That looks great! For teams that didn't play in a particular round, can you add them below the last game in the round, but about the prediction engine scores? Perhaps something like "Teams that didn't play this round: TEAM1, TEAM2". Be careful not to include Tasmania until they enter the competition.

99. Let's move onto W5

100. Ok, a few changes needed here. Instead of "What the engines think" use "Why do we predict this?". And each time we list the prediction engine weighting, it should be in the form of "(25% weighting)" and it should go after the prediction i.e. "SYD by 13 points (25% weighting)". `The consensus should also state "points" after its prediction "Consensus FRE by 23 points (94% certain)". And finally, when you open the prediction engine section for a game, it should close any other prediction engine sections opened, i.e. only one prediction engine section should be open at anyone time.

101. For the case of past games, instead of saying "Why do we predict this?" say "Why did we predict this?"

102. Let's add hover over for the prediction engines. If a user hovers their mouse over a prediction engine, it should display the output from 'awful engines explain <engine-name>'

103. Change the hover so it is only on the prediction engine name, not the whole row.

104. Remove the "tuned" section from both the CLI and web version of the prediction engine description.

105. Let's do W6 and W7

106. I see that when all prediction engines agree you add a label in the top right hand corner (for example 2026 Round 13 Hawthord vs Western Bulldogs). However the color should be dictated by whether the preictions were right or wrong. In the example I gave, the label should be red because all the prediction engines said Hawthorn, but the Western Bulldogs won. If all prediction engines agree and get the result correct for historical games, the color should be green. For future games, it should be another contrasting color, maybe light blue.

107. Let's add that --open option so that the web page is automatically opened.

108. Ok, let's add a button in the masthead for showing the ladder. It should have a picture of a ladder that matches the style of the page and the word "ladder" as well. It should display the current premiership ladder for that point in time as a pop-up window, and contain the same information as "awful table" shows. If viewing a historical season/round it should display the ladder at that moment in time.

109. When the ladder is clicked right now, i.e. before the season starts, it should display the ladder as it was at the end of the previous year.

110. Please rename the CLI command "awful table" to "awful ladder" to match the GUI

111. Ok, let's make a change here. If both teams have the same number of days break, do not include Break in the consensus. Display a "-" just like we do for Travel if both teams are from the same city.

112. Let's regenerare the README samples so the correct value for Break is displayed

113. Let's add a new CLI command, "retune". This needs to perform the same actions that you do when I ask you to tune the consensus percentages. i.e. run scenarios at different prediction engine weights to find the best tipping score possible with the available engines. To be clear, number of correct tips is primary, margin is secondary. Before we make code changes, please outline the approach you will take to find the optimal consensus weights.

114. That sounds great! Please go ahead and implement.

115. When executing a retune (awful retune) please print out the seed used, so the user knows what one was used.

116. Let's add a new subcommand to "awful". I'd like to create a "static" option that builds a pure html, css, and javascript version of the application which could then be hosted on the public internet (we'll talk about setting that up later). What I mean for a static version is that each round of each year shall be visible from the website, along with the scoring consensus that the app gives for that round. To start with, let's plan this out into milestones, and an approach that I can approve.

117. Why did you suggest "site" instead of "public_html" ?

118. I'd like to use Github pages for hosting (and then I'll also use "awful update && awful serve" automated weekly during the season. Is public_html easier?

119. For now, add the github action as a seperate milestone at the end of what we've planned. Let's progress with S1. No commits, I'll review the outputs.

120. Ok, let's commit these changes.

121. Start S2

122. S3

123. Commit the working tree changes with a sensible message.

124. S4

125. S5

126. Ok, before we go to S6 we need to talk about site/ 

Don't we need to commit this directory, with a CNAME file in it, so that github pages work?

127. let's just use mrda.github.io/awful/

128. Start S6

129. Ok, in the github action I'd like us to do an "awful update" to get the latest round data, and then an "awful static" to generate the static site. We're not using the committed database, rather we're pulling the latest data when the github action is run. I think this means the question you asked is moot.

130. So we use the committed database as a starting point (leave it committed) but then we'll update it (awful update) which will only pull data changed since last time (which will only be the latest round's data). Let's set the AWFUL_CONTACT env in the github actions file to be a good netizen. I agree with your scheduling suggestion. Let's go ahead with S7. Query if you're uncertain about what I'm asking for.

131. Commit the working tree changes with a sensible message.

132. I'm getting this on the workflow run: Unable to resolve action `astral-sh/setup-uv@v10`, unable to find version `v10`

133. Let's adda favicon to the statically generated site

134. Let's add a new thing. I'd like to keep track of a per season score that the awful consensus footy tipper has got right. So in addition to "awful got 5 of 9 right!" I'd like a running tally, i.e. (40 or 45 tips correct this season). This should go under the bar graph and percentage.

135. This should work for historical seasons and for the current season

136. I'd like to change the behaviour of the Ladder for the current season. If the ladder is selected for a round which has already been played, display the ladder at that point of time.
But if we are displaying a round that hasn't happened yet, calculate what the ladder would look like if all the games went as per awful's consensus prediction. We should not display the percentage information for future round tables since we're not predicting scores. We should also indicated a "Predicted" banner across the top of the ladder popup in the case of displaying the ladder for a future round.

137. Ok, let's talk about a partially complete season. If we have real data for completed games (ie. we retrieved actual results during a round) use those. For games we don't have results for, either because they haven't been played yet, or because we haven't retrieved the latest data, predict the result and use that for the table.

138. I meant round

139. Unfortunately there's at least one bug here. The popup for the ladder for 2027 Round 1 is cut-off. Can you investigate?

140. Can you update the Squiggle User Agent to refer to my email address?

141. Ok, let's change the github pages deploy script so that it doesn't call "awful update" but instead only does a "awful static"

142. Ok, just comment out the site's timestamp for now. I might put it back eventually.

143. And let's remove AWFUL_CONTACT from pages.yml

144. Update the deply script so that it uses the committed database file

145. Ok, for the github deployed version I'm getting the following when I display the ladder for future rounds.

146. More polishing... If we select a previous year, we should default to the last round of that year

147. What's the current version number?

148. Let's bump that to 0.3.0 and commit that

150. What's left to do?

151. Let's consider home ground advantage. Look at the downloaded data and work out the win/loss ration for home teams when playing at their home ground. Report that back to me in a table, and also save that aside so we can use that to potentially tune the home advantage engine later.

152. How do you see us best using this data? Is this a matter of margin only, or should it influence our prediction of win/loss?

153. yes, write the plan for F7 and F4. But I'd like the calculation for home-and-away lift to be generated dynamically, not a once-off static representation. That way in future seasons should the impact change awful will respond accordingly.

154. Let's leave learned advantage off for now, but please include a note in the README indicating the capability has been built but is currently turned off since it doesn't improve the consensus accuracy.

155. While that's going, is there anything else to consider for our investigations today? We've looked at consensus accuracy, but is there any improvement that can be made in margin?

156. yes, fix 1-4 and add the wording for 5. Thanks for finding (and fixing) these issues.

157. Let's bump the version number, commit, and push

158. Just a minor change, add a "-v" flag which is a synonym for --version. i.e. just like -h is for --help

159. push it

160. For the web version, live or static, add a "(C) Copyright <current year>, Michael Davies. Version <current-version>" at the bottom of each page.

161. push it

162. Let's build an interface to a backup source of AFL data. We'll default to Squiggle, but the CLI user can request pulling data from a different data source. Let's do this work on a new branch, "api sports data". Build your interface looking at https://api-sports.io/documentation/afl/v1 for AFL data. If the user specifies this API, they'll need to have an environment variable APISPORTS-KEY defined with a pre-registered API key. I'll do this for you ahead of time, you'll find it in awful/.apisports-key - just make sure you don't commit this file accidentally. Build out all the same data as we would as if we were using Squiggle, prompting me if you run into any concerns. There's a limit of 100 requests per day, so please be frugal, during implementation save the raw results and use them again if necessary. Try and complete this task inside that request budget.

163. Yes, let's push that branch to github. We won't merge it back to main now, but I'll think about it for later.

164. Let's go back to main

165. Ok, please make sure on main we're ignoring .apisports-key and .apisports-cache

166. Let's rename AWFUL_CONTACT to AWFUL_USER everywhere and mandate it be set to an email address when 'awful update' is run. I've put me email address in a file .awful_user so add this to gitignore. If the users doesn't have AWFUL_USER set in the environment, check for .awful_user , if neither give you a sensible email address, exit and complain.

167. And let's update the version by 0.0.1. Commit and push.

168. What other free data sources could I consider that have current season data avilable for consumption?

169. How about fitzRoy? Could we use that?

170. Please write up your investigation into data sources and put it into ALT-DATASOURCES.md for future humans and AIs to consider

171. We need to add to "## Why look" something you don't know. Originally I added an "awful update" into the Github Pages deployment, but that only succeeded once. After that Squiggle blocked the IP address. We don't want to break fair use or the T&C's, so we need to consider other datasources, especially for in-season updates. Can you add wordy words that cover this additional information?

172. commit and push it

173. Let's start a new piece of functionality, so bump the version number to 0.5.0. Let's add a new feature "awful results" which displays the tips correct for the seasons it knows about. Produce a table with year, tips correct, games, percentage. Let's add this to the web version (static and dynamic) via a button to the left of "Ladder" for "Results". We'll need an icon there (just like ladder) which you can propose. This data is independent of the current year and round, it just scores the historical tally for awful's tipping success.

174. have two commands, but the code to calculate success can be shared

175. Looks great! But I do think a bar graph would be better for the Results button icon.

176. Commit and push. Thanks.

177. Please remove the comments in the workflow about running automatically during the season. We're not doing that now because of Squiggle API limits. Also I installed gh for you.

178. Let's first bump the version number by 0.0.1 and then commit and push

180. Let's write a quick test to see if the "results" functionality displays the results so far for a season in progress.  i.e. half way round 2 in 2027 we should be able to see how awful did for the first 13 or so games. This should be displayed via awful results and in the web version. Write a test and check that one out. Bump the 3rd level version identifier if a test doesn't already exist.

181. Just commit, don't push for now.

182. I just had a thought about scheduling deployments. Can the github deploy script check awful's version number, and if it changes, then start a deploy?

183. That sounds great, please do that. Let's bump the minor version number by 0.0.1 as part of that.

184. Let's add a couple of small usability fixes. 1) In the web interface title we have a football icon and the name of the app, "awful". Let's make those links to the current round i.e. the sit's base url. 2) Let's rework the footer. I'd like the copyright attribution be left aligned, but then add "View on <octocat> GitHub" where <octocat> is a monochromatic octocat symbol using an appropriate contrasting colour for the site (perhaps a colour from the football icon in the header), and the whole "View on <octocat> GitHub" is a link to https://github.com/mrda/awful. While we're at it, bump the minor version by 0.0.1 but don't commit. I'll review first.

185. One update - the footer text for View on Github. Please use the same size, colour, and weight font that you use for the copyright assignment in the footer. Only the octocat logo should be in "leather"

186. Another small change, this one needs no version bump. Let's make "Michael Davies" in the footer be a link to https://michaeldavies.org And let's implement the same animation for hover here that you did for the "View on GitHub"

187. Have we implemented dark/light mode? If so, can the user switch between them?

188. How would it visually distinguish Auto? Light and Dark have an obvious effect.

189. Let's go with the icons: half-filled circle, sun, moon. Please add tooltips for this. And while we're at it, add appropriate tooltips for the Rsults and Ladder buttons too. Bump the minor version too.

190. Let's change the tooltips for the Theme button to "Theme: Auto", "Theme: Light", "Theme: Dark". 
And let's change up that right side of the header. Instead of using pills for results, ladder, and the theme selector, let's use bare text for results and ladder, leaving the icon for the theme selector. Seperate them with a vertical bar. Keep the tooltips. Keep them right aligned.

191. Is the highlight color for hover on Results and Ladder the same as "View on Github" and "Michael Davies" in the footer? If not, make the header hover color the same as what is used in the footer

192. For the web interface, 1) Change the date from "WED 17 MAR" to "WED 17 MAR, 2027". i.e. add the year. 2) For the consensus position for each game, i.e. "Consensus SYD by 10 points (89% certain)" please use the capitalised team name, not it's abbreviation. i.e. "Consensus SYDNEY by 10 points (89% certain)"

193. Since this is a bigger change, let's update the version number to 0.6.0. Once you've done that, commit and push.

194. Let's try some experimentation on a branch, let's call it "scoreboard". Using this (https://www.reddit.com/media?url=https%3A%2F%2Fexternal-preview.redd.it%2Fmade-an-illustration-of-the-adelaide-oval-scoreboard-v0-id1_AnWEMSa6QbC4PcfGkxDZhlXoVVK75cZfQDMo-8A.jpg%3Fauto%3Dwebp%26s%3D5045d7aa9f639487e28a101bc753631d709b3250) as inspiration, let's try styling the "round-score" pill at the top of the page (for all cases, current round and historical rounds) to make it look a little bit like the Adelaide Oval scoreboard. The key elements are the top of the scorboard with the clock, and the red brick bottom, which would need to remain. The black section with yellow and white text is what we would customise for the information we wanted to convey. Can you first generate two mockups of what "No results yet. The round score appears after the first game" and what "

ROUND SCORE
awful got 5 of 9 right!
56%

151 of 207 tips right this season
73%

" could look like with an Adelaide oval scoreboard themed "round-score" section?

195. Ok, that's amazing! Just one small change: Drop the "V" between "AWFUL" and "ROUND" at the top of both images. Regenerate the mocks for me to look at please.

196. Yes, build it in, with the clock showing the next game's start. Bump the version number to 0.7.0

197. Let's commit and push this branch.

198. Let's add a tooltip for the scoreboard we've just added. Let it say "If you want to know more about the Adelaide Oval scorebard, see https://en.wikipedia.org/wiki/Adelaide_Oval" and make that URL clickable. If clicked it should open that page in a new tab.

199. Bump the minor version and commit to the branch

200. Let's push the branch. Then merge the branch back to main. I'll then manually review

201. Let's push main.

202. In the git log you've written "Log prompt" instead of the correct history for that commit. Why?

203. Thanks, in future, please don't commit prompt-only commits. But also, let's go back and squash those 6 "Log prompt" commits. I know that rewrites history, but it clutters up my git log and I like to keep things clean.

204. Let's keep those backup safety branches for now. I might clean up later. Please remind me in a month's time to reconsider.

205. Let's commit those changes, with the commit note indicating we've done some git cleanup. I'd like to record that we've done that.

206. Ok, so I'd like to change the circles with the team colours in them. Can you add a thin black line around the circumfrance rather than the translucent white circle we currently have?

207. That looks schmick!
Let's consider the header now. The text "Results" should be renamed "Tipping Results". In the pop-up that appears, let's use colour grading for the horizontal bars. The best year's result, 2022 should be green, and the worst, which is 2017, should be red. Every other year should be a graded colour inbetween red and green.

208. On narrow screens (like mobile) feel free to use "Results" instead.

209. The colour of the "All" bar graph should be appropriate for the overall percentage achieved. Also, let's change the behaviour of the worst season (currently 2017). The bar graph should be fire engine red, as it's the worst. And we should also colour the percentage the same colour, this way the best percentage is green, the worst is red.

210. Let's change the "All" bar graph colour to a mid blue.

211. That looks good. Let's add one more detail to the tipping results pop-up. Let's add another column after the season called "Best Team". For each year display the team colour circle of the team that finished top for that season. Add a tooltip for each cicle with the number of wins from games played, for example, for 2026 it would say "Freemantle, 19 wins from 23 games"

212. Let's bump the minor version number, commit, and push

213. I'd like you to create a CHANGELOG.md for this project, giving a one-line reason for the version changes I've made in the project.

214. Write a CONTRIBUTING.md file indicating the contributions need to come as pull requests referencing the issue the PR resolves , issues should be reported in Github.com, and other standard boilerplate information for a GPL v2 or later project.

215. I've made some changes since your creations, please review them for me

216. Fix these two issues you identified: make sure CONTRIBUTING.md is prominant in the README.md

217. Let's bump the version to 0.99.0, commit and push all changes. We're at v0.99.0, woohoo!

218. Yeah, let's tag and make a GitHub Release for 0.99.0. Push as needed.

219. If I ask for a commit and/or push, remind me that I need to use pull requests now that we've released a 0.99.0 version. Still let me make commits and pushes if I confirm that with you.

220. Please review the News section in the README.md file

221. I'll let you make those changes, please prompt me for the questions you want answered.

222. Commit and push these changes

223. Commit directly. I won't move to pull-requests until we hit 1.0.0. Please add that to your memory.

224. When we're doing the initial load and we have a tumbling football, artificially increase the loading time so that users have a chance to read the whimsical comment there. Maybe wait an extra 2 seconds? Or propose something else that you think will fly.

225. I still think the time is too short, add an extra second.

226. I know this is a bit painful, but the extra second delay is a little bit too much. Please change it to only 500ms instead. That shoukld give enough to make it visible without causing the user to wait too long.

227. Let's bump the version by 0.0.1 and then commit and push.

228. I've just run 'uv run awful ladder 2027 24' and that shows a different result from the web version of the predicted table at the end of the 2027 season. Why is that?

229. Let's make the CLI ladder command behave the way the web version behaves. Please update all documentation accordingly too. Bump the version by 0.0.1 but don't commit yet. I'll manually check.

230. Before we finish off for today, can you please make the web pop-up for ladder be resizable by the user? If they have a bigger screen, they should be able to see the complete ladder without scrolling. But also make sure there's a reasonable minimum size too.

231. Commit and push.

232. Let's build another prediction engine - "Ground Advantage". Here we will look at the winning (or losing) percentage a team has at each ground. Some teams play well at some grounds, others have grounds they hate playing at. Let's build the engine and see if there is any strong predictions we can gain from the data. Once you've built the software, present a table for me to look at here: for each team, identify their best winning ground and the worst losgin ground. In addition to identifying the ground, provie the percentage for each.

233. Don't commit the change, nor bump the version number, nor include it in the consensus... for now :)

234. Let's make a change so the Walk-forward line isn't affected by 0% consensus weight engines.

235. What if we only consider win/loss rates that were outliers? i.e. only consider teams that have >= 80% win rate or <= 30%. Does that provide a stronger signal?

236. Let's put all these changes on a new branch, "new prediction models".

237. Let's try a new prediction egine analogous to "Ground Advantage" but for teams. Do some clubs have an easier time winning against some other teams? Let's run that experiment, and present a similar table for best/worst teams win record.

238. Let's create a new pop-up, which is available when you click on a team name for a game in a round. It should present the team's record against their opponent. And their record at this ground. And their last 3 game results (if round < 3 only display games for the current season). And their current ladder position.

239. That's looking great! But let's remove the "See <other team>" button at the bottom of the popup.
And let's include another section under "Last 3 Games" titled "Head-to-Head" for the last 3 games played between these two opponents.

240. Commit these changes to the branch

241. Let's add a new feature: Editing consensus in the web app. Let there be a new item to the left of "Tipping Results" that opens up a dialog where the user can edit consesus percentages. Each engine should be in the left column, with a horizontal slider set to the current rating. The total of all sliders should not exceed 100%. If a tipping engine percentage is reduced, another one can be increased. At the bottom there will be a reset button to reset the consensus percentages to the saved default values. As the sliders move, update the consensuses saved. When this is done for the CLI, the database stores the user's changes. But in the static and hopsted web apps, the consensus percentages will need to be stored in the browser, right? Ask me any clarifying questions, or present to me different options for me to consider.

242. (Answers) Storage: Browser everywhere. Sliders: Auto-rebalance. Rounds: Every round. Scope: Cards + round score.

243. How much effort would be to use the custom consensus weights in the web versions for Tipping Results and the historical views of games?

244. (Approved the plan to use custom consensus weights for Tipping Results, the season tally and the predicted Ladder.)

245. Ok, let's commit all outstanding changes to the branch

246. I'd like to change the way the web edits consesus weights. Instead of reducing other sliders to accommodate for an increase in what the user changes, I'd like to maintain an "unassigned percentage" field which the user can "use up". That would allow me to reduce "Hopme Ground" to 0% and increase "Ground Advantage" to 10% without impacting the other percentages.
While we're here, can we increase the width of the dialog on a desktop browser (maybe by another 50%?) so all consensus weights fit on the screen simultaneously? Tell me if that isn't a good idea and propose an alternative if that is so.

247. The header is becoming crowded. Let's change it to a hamburger on the right side with Ladder, Tipping Results, and Consensus as items inside. What should the order be with the theme selector? Should the hamburger be far right, or the theme selector?

248. Change "Reset to awful's weights" to "Reset to the default weights"

249. Let's rename the branch to "next-version". And let's bump the version number, commit, and push all of that. Then merge back into main.

250. Let's add a "Randomise!" button to the Consensus Weights popup (Please capitalise "Weights" on the popup too). When this new button is pressed it randomises the prediction engine weights, while still obeyiong the 100% in total rule. Up to a third of the engines can have a zero value, but no more. The colour of the randomise button should be a rainbow gradient, just for fun.

251. What's the current version number on uncommitted changes?

252. Bump to 0.99.4, commit and push main.

253. On the consensus weights pop-up, change the coour of the unassigned pill and the reset to default weights button to greem rather than red

254. Bump the version number by 0.0.1 and commit.

255. Plan: What other ideas do you have for improving tipping accuracy? Write up the best options and add them to PLAN.md

256. Add those ideas to PLAN.md please

257. One idea I had was to consider DreamTeam (DT) and SuperCoach (SC) points for players, which is available here: https://www.fanfooty.com.au/coach/statmachine.php What if you looked at the top 10 or 15 players per club and see if there is a correlation between teams with higher DT/SC points and win/loss prediction.

258. How about this data source: https://www.legz.com.au/afl/players/stats/fantasy-points Could we use that?

259. Let's build T1 - a prediction engine built on scoring shots data. I approve doing a once-off pull down of scoring shots data from Squiggle. And then I'd like the standard "Goals-Behinds (Points)" scoring to be displayed.

260. Let's bump the version to 0.99.6. No let's see if trying shots in Elo and Form improves tipping accuracy.

261. Can you use the data you pulled from Squiggle to update the database that's committed?

262. You can blow away from personal database and just use the updated checked in version

263. yes fix the setup.sh backslash

264. I don't like the change in differences in font in the web interface for goals.behinds and (points). Make them all the same size.

265. I'd like the goal.behinds part to follow the points part. Winning teams stands out, losing team is muted, draw stands out.

266. Let's move the tooltips for the ratings engine from the per round game card in the "Why did we predict this?" section to the Consensus pop-up.

267. Take the consensus ratings from my local database and apply them to the repo's database. Then bump the version by 0.0.1 and commit and push.

268. I'm sorry, the consensus ratings odn't apply for past rounds? Why not? Can you make it so?

269. fix the 72% display, commit, and push

271. bump the version by 0.0.1, and commit and push. For the commit message, say it's minor web cleanups.

272. Ok, let's try this combination-margins-engines approach (use that as a new branch name). Let's implement that on a branch and let's see if if improves our tipping predictions.

273. Let's commit the branch, but don't merge it back to main. We'll leave this as an experiment. Mark the experiment as failed in the PLAN.md and let's move on. We can commit that PLAN.md change on main. No version bump.

274. Look at https:://github.com/mrda/awful do you think there's an opportunity to introduce recency bias into any of the prediction engines? Ie weight recent years' data more than earlier years. Maybe the last 5 years stronger than the previous 5 years

275. Let's go with the weight halves every 3 years for retuning. Bump the version by 0.0.1 and commit and push.

276. Let's run this and see if it works: uv run pytest tests/test_static.py::test_static_command_builds_the_site -v

277. That was on Python 3.14, right?

278. Can you try with python 3.13? I think there's a flake in the tests on the earlier python version

279. Yes please, but let's just run once to see if it fails at all first

280. ok, let's move forward with python 3.14 and greater. Then can you check this patch 'git am 0001-Count-recent-seasons-more-when-retuning-0.99.9.patch' to make sure it passes the tests, if it does, commit and push

281. I've put the patch in ~/Downloads

282. run awful retune to see the new weights. Let me know if you see an improvement

283. Let's try another experiment: Tune engine constants walk-forward. See what we have discussed in PLAN.md. Let's see if using a chronology timeline assists.

284. Yes please, record these results in PLAN.md and mark this experiment as done. But I think the results are significant for Form that we should tune Form on the last 3 seasons, and leave everything else as it is. How does that sound to you?

285. Set Form to 12 games, commit and push.

286. Ok, let's bump the version by 0.0.1, commit and push. (Aside: the other commit was made by Claude in the cloud via my phone when I was sitting around watching TV and I had an idea, just so you know how that changed happened :-)

287. Explain to me how retune is implemented.

288. What would be the downsides to doing more runs and more combinations to try and find a better consensus weighting? retune doesn't take long, what if we ran twice as many combinatorial examinations?

289. Let's record this result in PLAN.md as an investigation as well. commit and push too.

290. Let's update the Ladder prediction engine. When calculation the differences in positions between two teams, only consider the win-loss ration, not the percentage. i.e. if two team play each other and one is 3rd on the table and one tenth, but the team who is tenth is tied in games won with the teams in position 8 and 9, then the difference between them is not 7 but 5.

291. Let's keep the new lader rule, bump the version by 0.0.1, and commit.

292. Now, let's retune to see if there's any improvement.

293. Let's add a tooltip to the Randomise! button. It should say something like randomise all consensus weighting, no guarantees it will improve your tipping, but also no guiarrantees that it won't!

294. Let's add a new feature, "Team Results" which goes in the humburger menu. We should have a pop-up that allows the user to choose from a team drop-down list, and a year drop-down, which displays the results for that team/year combination. It should show Round Number, home team, away team, scoreline, prediction, actual result (for previous years), and ladder position for that team at the end of that round. Bump the version number by 0.0.1.

296. Great! Can you add a predicted correct tips for the selected team to both the web and CLI versions? i.e. awful predicted Adelaide correctly 76% of the time.

297. Let's commit and push everything.

298. Let's start a new piece of work on a new branch called 'investigate-tipping-odds'. We'll need to plan this work out first. We'll need to investigate which free source of betting odds are available for use. Ideally it needs to cover the seasons we've stored. We'll treat it like the data from Squiggle, we'll download local copies and cache it in sqlite so that we don't unnecessarily hit the api. What the source of data will need is betting odds during the season, round by round, so we can incorporate that into a new prediction engine called "tipping odds". If we are forward-looking and we haven't downloaded odds for a game, we just ignore this engine. We only download data when the cli user requests it (just like awful update). Maybe the cli option should be 'awful update-odds'. Beyond the pull of hiostorical data, which should only occur once, When awful update-odds is run we only update the odds for future games. If we ran it early in the round, and then again later in the same round, we would expect the odds to change, which may change this engine's prediction, and ultimately the consensus position for the round. For this investigation, please put betting odds data into a new sqlite database and leave the existing game data sqlite database alone. Only commit changes on the branch. It's not certain if we will merge this back into main, or even if we will push the branch.

299. Let's make the betting odds data source more explicit by having tweo databases. Take the current odds.db and rename that odds-historical.db (for the AusSportsBetting data) and then for The Odds API (once I get a key) put that in a new odds.db The tipping-odds engine should consult both databases.

300. I've created an API key, it resides in .the-odds-api-key.txt Please never commit this, and please add it to .gitignore. As the season is not underway you won't be able to test current season odds, but please test the small API retrieval to prove that you can. We'll have to wait until the season starts before we can test in round results.

301. Can you update the code to look for the api key file, and if it doesn't exist there, or as an environment variable you previously specified, report to the cli user that they need to get a key. Perhaps reference they can do that at https://the-odds-api.com/ ?

302. Bump the version number. Also, can you display the tipping odds next to "Tipping Odds" in both the CLI and web?

303. Walk back over past seasons, where the betting odds were better than $1.35, how often was the tip correct?

304. Try that again, but use $1.30 as the cutoff

305. Find me some examples where the betting odds for $1.30 or shorter and awful's consensus disagreed

306. Let's do a bit more analysis here: for the cases where the bookmakers were right, is there any systemic reason why? Is there something we could build into one of the engines to account for this?

307. Please record this analysis in PLAN.md and add "follow short-priced favourites" as a future investigation once the 2027 season is well under way

308. When the odds are shorter than $1.36 (ie. <= $1.35) please bold them in both the CLI and web interfaces

309. Ok, I want to run a manual test to see that the web interface behaves correctly when there is no historical odd database available before I push (for that matter I'll test the cli as well). Shoudl I just move the db to a temporary filename and awful serve?

310. Sorry, I misundaersood. Let's make sure both odds.db and odds-historical.db are not committed or referenced in setup scripts. And can you test to see that awful behaves as expected if they aren't present?

311. Commit everything, merge back to main, and push.

312. Let's not tease people. If there are no tipping odds databases, don't display the tipping-odds prediction engine in the "Consensus" popup, or in any game card in any season.

313. Put a note in the README.md about how people can add in tipping odds for their local installation, but also MAKE IT CLEAR that they should not publish that data and violate the T&C's. Then you can bump the version as suggested, commit, and push.

315. Create a new popup called Streak that is triggered by a button on the round view of the web version. We want to list the games (home vs away, betting odds, predicted team bolded) where the consensus view is > 90% and the tipping odds are shorter than $1.35. If the tipping databases are not present, don't display the button. Bump the version.

316. Can you give me an example where the away team meets the streak criteria?

317. Can you identify any examples where awful says 100% but the tipping odds are longer than $1.35

318. I'm ok with this. Let's make the Streak pill always available. And let's change it's behaviour: if there are no tipping odds databases available, use awful's consensus at 100% as the determinator. But if we do have tipping databases available, use the combined criteria as before - awful's consensus is >= 90% and the betting odds are shorter than $1.36

319. Great! Now create a CLI equivalent command "awful streak [season] round". i.e. same interface as "awful round", but invoking the streak capability we just wrote.

320. One more thing to add. If you click on streak, or run "awful streak ...", and there is an odd.db database, but it hasn't been updated, and it's for a round that either has already started, or will start next week, prompt the user to run "awful update-odds" from the command-line.

321. Currently vscode is reporting 12 problems, can you investigate and fix?

322. yes, clear the test file problems too. Add pyright. Commit and push once you're sure all tests pass.

323. Let's talk security - are there any project dependencies that should be updated because of security advisories?

324. yes, upgrade those six packages, test, commit and push if everything passes.

325. bump the version by 0.0.1, commit and push. Note in the commit that we're updating project dependencies to try and keep things secure.

326. On the CLI, if I run "awful streak" it reports back that YEAR is missing. This is incorrect, it is ROUND that is missing. The "awful round" command has the same problem. Please diagnose and fix.

327. If I run "awful streak 3" it simply tells me that "No game this round is that safe. Maybe sit this one out." That's not entirely correct. Instead of this message it should report that there is no tipping-odds available for this round (as per our previous discussions). It should indicate that a "awful update-odds" could be run if we're winthin the timeline where odds should be available. The message "No game this round is that safe. Maybe sit this one out." is appropriate for any round where odds.db contains odds never than that game date.

328. Can you give me a historical round where there are no streak recommendations?

329. Let's bump the version, commit, and push.

330. remove the hourly automatic Squiggle check from plain awful, thanks.

331. Yes please, put in a statement which says data was last updated X days ago in the CLI version only. Bump the version, commit and push

332. /code-review

333. /code-review --include-pre-existing .

334. /code-review --help

335. /code-review max --include-pre-existing .

336. fix the remaining lower-ranked issues from the review

337. Let's add some new LOADING_LINES entries: "Recruiting the 19th Man at Adelaide Oval…"  "Invoking the spirit of old '46'…" "Searching for tips as brilliant as Barry Robran…" "Tipping winners is almost as tough as Garry McIntosh…" "Our tips don't suffer from the Colliwobbles…"

338. There's a small bug I just saw: For games in the future where there is a bye, the grammar is incorrect. For example Round 15, 2027. It hasn't happened yet, but it says, "Teams that didn't play this round: Essendon, Hawthorn, Melbourne, Western Bulldogs". It should say "Teams that won't play this round: Essendon, Hawthorn, Melbourne, Western Bulldogs".

339. Review https://www.abc.net.au/news/2025-08-31/computers-algorithms-afl-tipping-random-outcomes/105716120 Is there are ideas here about how we can build another prediction engine?

340. Let's add a table to our database which details best-in-class winning tip prediction percentage against year. I've gathered this data from google searches.

2017 76%
2018 76.8%
2019 78%
2020 79%
2021 79%
2022 78%
2023 79%
2024 77%
2025 79.7%
2026 74.8%

341. Let's display this data on the "awful's tipping record" pop-up as a new column before the bar graph. To neaten things up, let's compress the existing results, i.e. for 2026 let's do "150 / 207 72.5 %" as a single column.

342. Let's add this to the CLI as well.

343. I just noticed when running 'awful results' that the worst season is not displayed in red. i.e. 2022 is in green, so 2017 should be in read because that is the lowest percentage

344. Bump the version as well. No push.

345. Let's investigate MAE as mentioned on https://squiggle.com.au Let's calculate MAE using the predicted margins that awful came up with against actual game results for the past seasons we have data for. Generate a table of MAE for each season.

346. Should we use MAE to either adjust tips or margins for future predictions?

347. Let's add another feature. "awful calendar 2027" should create calendar entries in Google Calendar for the whole 2027 season. The entry should be for 8am on the last workday (Monday to Friday) before the first game of the round. (Chose: write a calendar file to import, rather than signing in to Google; for a Thursday night game the entry is on Wednesday, the day before; skip rounds until the AFL sets their dates.)

348. this should work for future years too, i.e. 2028 and beyond

349. Let's make sure those ics files don't get committed accidentally. 
And let's also do a detection, if a file exists, for example "awful-2027.ics", and we run "awful calendar 2027" again, create another calendar file "awful-2027-2.ics" with the confirmed later rounds.

350. Let's create a new feature: post to social media. Let's create a YAML file, socials.yaml, with account, and nested username, password. Let's add this to .gitignore. We'll start with Bluesky, awful has an account awful-footytips.bsky.social Write an integration that builds a Bluesky post and displays it in the CLI when you do a "awful social predict <year> <round>". That will build a post consisting of a simple list of games with the predicted result, i.e. Footy Tip Predictions for Round 1, 2027.  SYD vs GEEL. Sydney by 11 points. <other games>. Brought to you by Awful <https://mrda.github.io/awful>.  And then "awful social post bluesky <year> <round>" will post that to bluesky using the credentials in the socials.yaml file. We'll implement Bluesky first, but likely to add X (was Twitter) and others later.

351. Let's jazz up that post a little! Maybe bold face the predicted winner.  Maybe make "Footy Tip Predictions for Round 1, 2027" a real heading? Maybe use the team flag circles? Show me what you've got!

352. Build the picture card

353. one small update, use the SVG football we already have been using.

354. Now let's build the mirror to "awful social predict" called "awful social score". Now we want to build a post that compares awful's prediction with the actual results. We want a tick or cross against each game, and the predicted margin crossed out and the actual margin recorded. This should be in a handwritten-style font on the web. We should support this in the cli and the web version.

355. Can you give me an example of "spot on" and a draw?

356. For the draw case, instead of a tick on the right hand side, write draw in green. Still count it as a correct tip.

357. That's great! Let's examine the apis I just asked for. Please show me the social predict and score, and the way of posting both.

358. How about if we went with:
awful social predict 2027 1  # for previewing a prediction
awful social predict 2027 1 --post bluesky # for posting a round's predictions to bluesky
awful social score 2027 1  # for previewing a scored round
awful social score 2027 1 --post bluesky # for posting a scored round to bluesky

I think that's more consistent.

359. Lower it to $1.20 (Streak's price limit, down from $1.35)

360. No, we should only have one price limit - it should affect bolded values and the tips themselves.

361. Let's keep a running total of awful predicted streaks that it got correct. Display the season's running total on the streak popup. When Streak gets a game wrong, we reset to zero and start over. For a round that hasn't started yet, display the current streak total (start a season at zero). If part way or after a round, display where we are currently at.

Now for the secret sauce. If we get a tip wrong, the next game scheduled is a "free hit". i.e. if the current streak total is zero, we can freely streak tip the next game with no consequences. Add that capability in, tipping the next game, and indicate that it's a free hit.

Let's also add in "best streak" for each year to awful's tipping record popup dialog box as a new column.

362. I think you should change it so that "the next game" is the one that starts only after the final siren of the previous game.

363. Let's add the < and > buttons for round advancement onto the streak popup as well.

364. Let's investigate making the bettings odds margin for a streak win dynamic. What if we started at $1.35 for the first 10 rounds, then switched to the current $1.20 for the remaining rounds. Would that improve the number of streak wins?

365. Let's add a --force which enables "awful social predict" to be posted even if the round has started.

366. Fix the "small known bug" you mentioned. (2026 Round 23 scrolls sideways on very narrow phones.)

367. Investigate the power rankings available at https://api.squiggle.com.au/#section_power and consider whether there's any value incoporating that into awful, either as a new prediction engine, or to augment another engine.

368. Investigate whether the strength of a team's draw impacts their win-loss ration. i.e. if a team plays many tough teams in a row, does that mean it's less likely to win a close game this week? Is there publicly available pressure data for games? Does playing weaker teams mean you are more likely to win close games? Can we derive a metric from ladder position, closeness of previous week's scorelines, or ELO comparisons?

369. Let's build a Gauntlet capability, which would sit alongside Streak. In Gauntlet you get to pick each team once only, and they must win to remain in the competition. Plan out how you would determine which team to pick in each round.

370. Something strange is going on when I click "Use my own" in the Gauntlet. It reverts to round 1. What's going on?

371. What's you've got for "use my own" isn't very intuitive, so let's just remove it completely. Only use awful's gauntlet pick.

372. Apply these 4 code-review findings with the minimal edits. Don't re-run the review. (The four were: a postponed game holding up the next Gauntlet pick; planned teams shown as used; narrow terminals losing the round number and results; and importing past odds changing earlier picks.)

373. If I run uv run awful gauntlet 2027 I get
✗ No 2027 round 2027 in the local data.
That's clearly not correct

374. Let's add GoatCounter analytics to the public static deploy of awful. My GoatCounter site is https://awful.goatcounter.com/

375. Will GoatCounter get included for all new deployments to GitHub Pages?
