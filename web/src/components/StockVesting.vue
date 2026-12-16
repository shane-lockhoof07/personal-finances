<template>
    <v-progress-linear :active="loading" :indeterminate="loading" color="#FFFFFF"/>
    <v-card justify="center" align="center">
        <v-card-title>
            <div class="w-100">
                <h2 class="text-h6 text-sm-h5">Stock Vesting Information</h2>
                <!-- Two companies to a row on every screen (one per row put the
                     second company a screen down on a phone). -->
                <v-row class="mt-2 mt-sm-4" justify="center" dense>
                    <v-col v-for="company in companies" :key="company" cols="6" lg="4">
                        <div class="pa-1 pa-sm-3 text-center">
                            <div class="text-subtitle-1 text-sm-h6 font-weight-bold mb-1 text-truncate">{{ company }}</div>
                            <div class="text-body-2 mb-1">Vested: {{ Number(getCompanyVestedShares(company)).toLocaleString() }}</div>
                            <div class="text-body-2 mb-2">Value: <strong>{{ shortMoney(calculateCompanyValue(company)) }}</strong></div>
                            <v-text-field
                                v-model="companyPrices[company]"
                                label="Price / share"
                                prefix="$"
                                type="number"
                                inputmode="decimal"
                                min="0"
                                step="0.01"
                                variant="outlined"
                                density="compact"
                                hide-details
                            ></v-text-field>
                        </div>
                    </v-col>
                </v-row>
                <v-row v-if="companies.length" justify="center" class="mb-2">
                    <v-btn
                        :loading="savingPrices"
                        color="primary"
                        variant="tonal"
                        prepend-icon="mdi-content-save"
                        @click="saveCompanyPrices"
                    >Save Prices</v-btn>
                </v-row>
            </div>
        </v-card-title>
        <v-card-text>
            <v-row align="center" justify="center">
                <v-table density="compact">
                    <template v-slot:default>
                        <thead>
                            <tr>
                                <th colspan="4" class="text-center"><h2 class="text-h6 text-sm-h5">Upcoming Vesting Dates</h2></th>
                            </tr>
                            <tr>
                                <th>Company</th>
                                <th>Date</th>
                                <th class="text-right">Shares</th>
                                <th class="text-right">Value</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr v-for="(item, index) in upcomingVestingEvents" :key="index">
                                <td>{{ item.company }}</td>
                                <td>{{ formatDate(item.date) }}</td>
                                <td class="text-right">{{ Number(item.shares).toLocaleString() }}</td>
                                <td class="text-right">{{ shortMoney(calculateValueForShares(item.shares, item.company)) }}</td>
                            </tr>
                            <tr v-if="upcomingVestingEvents.length === 0">
                                <td colspan="4" class="text-center">No upcoming vesting events</td>
                            </tr>
                        </tbody>
                    </template>
                </v-table>
            </v-row>
            <v-row align="center" justify="center" class="mt-6">
                <h2 class="text-h6 text-sm-h5">Add New Vesting Schedule</h2>
            </v-row>
            <v-row>
                <v-col cols="6" md="2">
                    <v-text-field
                        label="Company Name"
                        v-model="companyName"
                        type="text"
                    />
                </v-col>
                <v-col cols="6" md="2">
                    <v-text-field
                        label="Shares"
                        v-model="shares"
                        type="number"
                    />
                </v-col>
                <v-col cols="6" md="2">
                    <v-text-field
                        label="Start Date"
                        v-model="startDate"
                        type="date"
                    />
                </v-col>
                <v-col cols="6" md="2">
                    <v-text-field
                        label="End Date"
                        v-model="endDate"
                        type="date"
                    />
                </v-col>
                <v-col cols="6" md="1">
                    <v-text-field
                        label="Cliff (months)"
                        v-model="cliff"
                        type="number"
                    />
                </v-col>
                <v-col cols="6" md="2">
                    <v-autocomplete
                        label="Frequency"
                        v-model="frequency"
                        :items="frequencyOptions"
                    />
                </v-col>
                <v-col cols="12" md="1">
                    <v-btn @click="addVestingSchedule" block rounded="lg" :size="$vuetify.display.xs ? 'large' : 'x-large'" color="green">Add</v-btn>
                </v-col>
            </v-row>
            <v-row align="center" justify="center" class="mt-8">
                <h2 class="text-h6 text-sm-h5">End Stock Vesting Schedule</h2>
            </v-row>
            <v-row>
                <v-col cols="6" md="5">
                    <v-autocomplete
                        label="Company"
                        v-model="endCompany"
                        :items="companies"
                    />
                </v-col>
                <v-col cols="6" md="5">
                    <v-text-field
                        label="End date"
                        v-model="endVestingDate"
                        type="date"
                        hint="Vesting after it is cancelled"
                        persistent-hint
                    />
                </v-col>
                <v-col cols="12" md="2">
                    <v-btn @click="showEndConfirmDialog" block rounded="lg" :size="$vuetify.display.xs ? 'large' : 'x-large'" color="error">End</v-btn>
                </v-col>
            </v-row>
        </v-card-text>
    </v-card>

    <!-- Confirmation Dialog -->
    <v-dialog v-model="confirmDialog" max-width="500px">
        <v-card>
            <v-card-title class="text-h5">Confirm End Vesting Schedule</v-card-title>
            <v-card-text>
                Are you sure you want to end all stock vesting for <strong>{{ endCompany }}</strong> after <strong>{{ formatDate(endVestingDate) }}</strong>?
                <br><br>
                This action will cancel all future vesting events after this date.
            </v-card-text>
            <v-card-actions>
                <v-spacer></v-spacer>
                <v-btn color="grey" text @click="confirmDialog = false">Cancel</v-btn>
                <v-btn color="error" @click="endVestingSchedule">Confirm</v-btn>
            </v-card-actions>
        </v-card>
    </v-dialog>
</template>

<script>
import ApiRequests from '@/api/requests';
import { shortMoney } from '@/composables/chartFormat';

// Fallback price per share for a company with no saved value yet.
const DEFAULT_PRICE_PER_SHARE = 7;

export default {
    name: 'StockVesting',
    data() {
        return {
            cliff: 12,
            savingPrices: false,
            companies: [],
            companyName: '',
            companyPrices: {},
            companyShares: {},
            confirmDialog: false,
            endCompany: '',
            endDate: null,
            endVestingDate: null,
            frequency: 'Quarterly',
            frequencyOptions: ['Monthly', 'Quarterly', 'Semi-Annually', 'Annually'],
            loading: true,
            shares: null,
            startDate: null,
            vestingData: [],
            vestingDetails: [],
            vestedShares: 0,
        };
    },
    computed: {
        upcomingVestingEvents() {
            const today = new Date();
            today.setHours(0, 0, 0, 0);

            return this.vestingDetails
                .filter(item => {
                    const vestingDate = new Date(item.date);
                    return vestingDate >= today;
                })
                .sort((a, b) => new Date(a.date) - new Date(b.date))
                .slice(0, 3);
        },
        defaultCompanyName() {
            // Get the company name from the first upcoming vesting event
            if (this.upcomingVestingEvents.length > 0) {
                return this.upcomingVestingEvents[0].company;
            }
            return '';
        }
    },

    watch: {
        defaultCompanyName(newVal) {
            // Set the company name to the default if it hasn't been set yet
            if (!this.companyName && newVal) {
                this.companyName = newVal;
            }
        }
    },


    mounted() {
        this.fetchVestingData();
    },

    methods: {
        shortMoney,
        async fetchVestingData() {
            try {
                const response = await ApiRequests.getStockVestingSchedule();
                this.vestingData = response.data.vesting_schedule;
                this.vestedShares = response.data.total_vested_shares;
                this.vestingDetails = response.data.vesting_details || [];
                this.companies = response.data.companies || [];
                this.companyShares = response.data.company_shares || {};

                // Load the persisted price-per-share map, then seed each company's
                // price: a saved value wins, otherwise fall back to the default.
                let savedPrices = {};
                try {
                    const settings = await ApiRequests.getSettings();
                    savedPrices = (settings.data.values || {})["stockVesting.pricePerShare"] || {};
                } catch (e) {
                    console.error('Error loading saved share prices:', e);
                }
                this.companies.forEach(company => {
                    if (savedPrices[company] != null) {
                        this.companyPrices[company] = savedPrices[company];
                    } else if (!(company in this.companyPrices)) {
                        this.companyPrices[company] = DEFAULT_PRICE_PER_SHARE;
                    }
                });
            } catch (error) {
                console.error('Error fetching stock vesting data:', error);
            } finally {
                this.loading = false;
            }
        },

        async saveCompanyPrices() {
            // Persist the per-company prices as a {company: number} map. Coerce to
            // numbers and drop blanks so the stored value stays clean.
            const priceMap = {};
            this.companies.forEach(company => {
                const raw = this.companyPrices[company];
                const num = parseFloat(raw);
                if (raw !== '' && raw != null && !isNaN(num)) {
                    priceMap[company] = num;
                }
            });
            try {
                this.savingPrices = true;
                await ApiRequests.updateSettings({ "stockVesting.pricePerShare": priceMap });
            } catch (error) {
                console.error('Error saving share prices:', error);
                alert('Error saving share prices: ' + (error.response?.data?.error || error.message || 'Unknown error'));
            } finally {
                this.savingPrices = false;
            }
        },

        getCompanyVestedShares(company) {
            return this.companyShares[company]?.vested_shares || 0;
        },

        calculateCompanyValue(company) {
            const shares = this.getCompanyVestedShares(company);
            const price = this.companyPrices[company] || 0;
            return shares * price;
        },

        async addVestingSchedule() {
            if (!this.shares || !this.startDate || !this.endDate || !this.companyName) {
                alert('Please fill in all fields.');
                return;
            }

            // Format dates to YYYY-MM-DD if they're not already in that format
            const formatDate = (dateString) => {
                if (!dateString) return null;

                // If already in YYYY-MM-DD format, return as is
                if (/^\d{4}-\d{2}-\d{2}$/.test(dateString)) {
                    return dateString;
                }

                // If in MM/DD/YYYY format, convert to YYYY-MM-DD
                const parts = dateString.split('/');
                if (parts.length === 3) {
                    // Rearrange MM/DD/YYYY to YYYY-MM-DD
                    return `${parts[2]}-${parts[0].padStart(2, '0')}-${parts[1].padStart(2, '0')}`;
                }

                // Otherwise, just return the original string
                return dateString;
            };

            const vestingSchedule = {
                shares: this.shares,
                start: formatDate(this.startDate),
                end: formatDate(this.endDate),
                cliff: this.cliff,
                schedule: this.frequency.toLowerCase(),
                company: this.companyName
            };

            try {
                const response = await ApiRequests.addStockVestingSchedule(vestingSchedule);
                console.log('API Response:', response);

                if (response.data && response.data.error) {
                    alert('Error: ' + response.data.error);
                } else {
                    alert('Vesting schedule added successfully!');
                    this.fetchVestingData();
                }
            } catch (error) {
                console.error('Error adding vesting schedule:', error);
                alert('Error: ' + (error.response?.data?.error || error.message || 'Unknown error'));
            }
        },

        showEndConfirmDialog() {
            if (!this.endCompany || !this.endVestingDate) {
                alert('Please select a company and end date.');
                return;
            }
            this.confirmDialog = true;
        },

        async endVestingSchedule() {
            try {
                const response = await ApiRequests.endStockVestingSchedule({
                    company: this.endCompany,
                    end_date: this.endVestingDate
                });

                if (response.data && response.data.error) {
                    alert('Error: ' + response.data.error);
                } else {
                    alert('Vesting schedule ended successfully!');
                    this.confirmDialog = false;
                    this.fetchVestingData();
                }
            } catch (error) {
                console.error('Error ending vesting schedule:', error);
                alert('Error: ' + (error.response?.data?.error || error.message || 'Unknown error'));
            }
        },

        formatDate(dateString) {
            try {
                // Split the YYYY-MM-DD string and create a date object with explicit components
                // This avoids timezone issues
                const [year, month, day] = dateString.split('-');

                // Create date using local timezone (months are 0-indexed in JS)
                const date = new Date(parseInt(year), parseInt(month) - 1, parseInt(day));

                const options = { year: 'numeric', month: 'short', day: 'numeric' };
                return date.toLocaleDateString(undefined, options);
            } catch (e) {
                console.error("Error formatting date:", e);
                return dateString; // Fallback to original string
            }
        },

        calculateValueForShares(shares, company) {
            const price = this.companyPrices[company] || 0;
            return shares * price;
        }
    },
};
</script>